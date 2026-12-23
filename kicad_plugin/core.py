"""Core of the harness-docs plugin, kept free of any GUI dependency so it can be
unit-tested with a mock board. `board` is a kipy Board throughout. The toolbar
actions (actions.py) and the headless runner (__main__.py) are thin wrappers."""
from __future__ import annotations
import os
from dataclasses import dataclass, field

from harness.ingest import KicadBoardSource
from harness.ingest.kicad_ipc import board_path
from harness.specs import SpecStore
from harness.engine import build_harness
from harness.numbering import SCHEMES
from harness.emit import write_csv
from harness.persist import (WireNumberStore, collect_numbers, legacy_keys,
                             WIRE_NUMBERS_NAME)
from harness.review import (apply_review, build_review_rows, load_review,
                            review_numbers, review_path, write_review)

DEFAULT_SPECS_NAME = "harness_specs.yaml"  # looked for next to the board


@dataclass
class Result:
    wire_count: int = 0
    outputs: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    review_path: str = ""
    scheme: str = ""       # numbering scheme this run actually used


def _board_stem_and_dir(board, out_dir, stem):
    """Derive output directory + filename stem from the board file if not given."""
    if out_dir is None or stem is None:
        path = board_path(board)
        if not path:
            raise ValueError("Save the board first: the documents are written "
                             "next to the board file.")
        out_dir = out_dir or os.path.dirname(path)
        stem = stem or os.path.splitext(os.path.basename(path))[0]
    return out_dir, stem


def _build_numbered_harness(board, specs_path, out_dir, stem, res,
                            reclaim_net_name_numbers=False, scheme=None,
                            renumber=False, overrides=None, dry_run=False):
    """`scheme` overrides the spec file's `numbering:` for this run only;
    `renumber` discards persisted numbers (store + review `wire_no`) so the
    scheme reassigns everything from scratch. Explicit `nets:` numbers and
    intrinsic cable-core labels still win — they aren't persistence.

    `overrides` ({wire_key: {column: value}}, review-row shaped) are the
    interactive dialog's edits: they beat the store and the on-disk review
    table, and pinned `wire_no` values survive a renumber. When overrides are
    given, the disk review table's wire_no column is ignored entirely (the
    store carries those numbers; the table in front of the user is the truth).
    `dry_run` computes without writing the store."""
    source = KicadBoardSource(board)
    conn = source.load()
    res.warnings.extend(source.warnings)

    specs = SpecStore()
    if specs_path is None:
        candidate = os.path.join(out_dir, DEFAULT_SPECS_NAME)
        specs_path = candidate if os.path.exists(candidate) else None
    if specs_path:
        try:
            specs = SpecStore.from_file(specs_path)
        except Exception as e:
            res.warnings.append(f"specs '{os.path.basename(specs_path)}' not loaded: {e}")

    spec_scheme = (getattr(specs, "numbering", "") or "global")
    if scheme is not None and scheme not in SCHEMES:
        res.warnings.append(f"unknown numbering scheme {scheme!r}; "
                            f"using {spec_scheme!r}")
        scheme = None
    res.scheme = scheme or (spec_scheme if spec_scheme in SCHEMES else "global")
    if scheme and scheme != spec_scheme:
        specs_name = os.path.basename(specs_path) if specs_path else DEFAULT_SPECS_NAME
        res.warnings.append(
            f"numbering scheme '{scheme}' picked for this run only; set "
            f"'numbering: {scheme}' in {specs_name} to make it permanent")
    numberer = SCHEMES[res.scheme]()
    review_csv = review_path(out_dir, stem)
    res.review_path = review_csv
    review_rows, review_warns = load_review(review_csv)
    res.warnings.extend(review_warns)
    if renumber or overrides is not None:
        # A renumber (or a dialog session, which is authoritative) must not
        # resurrect old numbers via the review table; every other edited
        # column (notes, gauge, custom ones, ...) is kept.
        review_rows = {k: dict(row, wire_no="") for k, row in review_rows.items()}
    if overrides:
        for key, row in overrides.items():
            merged = dict(review_rows.get(key, {}))
            merged.update({k: str(v) for k, v in row.items()})
            review_rows[key] = merged

    store = WireNumberStore(os.path.join(out_dir, WIRE_NUMBERS_NAME))
    known = {} if renumber else store.load()
    known.update(review_numbers(review_rows))
    if reclaim_net_name_numbers:
        # After "apply wire numbers to net names", the store is keyed by the
        # pre-rename net names, so a renamed net would look brand new and get a
        # fresh number (P-001 -> 001 -> ... on every apply). A net whose name IS
        # a previously assigned number is that wire: let it keep its number.
        assigned = set(known.values())
        for net in conn.nets:
            name = getattr(net, "name", "") or ""
            stripped = name[1:] if name.startswith("/") else name
            if name not in known and stripped in assigned:
                known[name] = stripped
    harness, warns = build_harness(conn, specs, numberer=numberer,
                                   known_numbers=known)
    res.warnings.extend(warns)
    res.warnings.extend(apply_review(harness, review_rows))
    res.wire_count = len(harness.wires)
    if dry_run:
        return source, conn, harness, review_rows
    # On a renumber the store is rewritten, not merged: keeping entries for
    # absent nets would let a retired number collide with a freshly issued one
    # the day that net returns. Legacy net-name entries for the wires being
    # saved are dropped — those wires now live under their endpoint keys.
    store.save(collect_numbers(harness), keep_existing=not renumber,
               drop=legacy_keys(harness))
    if store.warning:
        res.warnings.append(store.warning)
    else:
        res.outputs.append(store.path)
    return source, conn, harness, review_rows


def _wire_number_net_names(harness) -> tuple[dict[str, str], list[str]]:
    by_net: dict[str, set[str]] = {}
    for w in harness.wires:
        if getattr(w.spec, "cable", ""):
            # Cable cores are identified BY their net name (<CABLE>.<core> from
            # the group bus) and already carry an intrinsic number; renaming
            # the net would destroy the cable grouping on the next run.
            continue
        number = str(w.spec.wire_no or "").strip()
        if number:
            by_net.setdefault(w.net, set()).add(number)
    names: dict[str, str] = {}
    warnings: list[str] = []
    for net, numbers in sorted(by_net.items()):
        if len(numbers) != 1:
            warnings.append(
                f"net {net!r} has multiple wire numbers ({', '.join(sorted(numbers))}); not renamed")
            continue
        number = next(iter(numbers))
        names[net] = f"/{number}" if net.startswith("/") else number
    return names, warnings


def _safe_renames(renames: dict[str, str], used: set[str]) -> tuple[dict, list[str]]:
    """Drop renames that would give two nets the same name: KiCad identifies a
    net by its name, so that would silently join two separate wires."""
    renames = {old: new for old, new in renames.items() if old != new}
    warnings: list[str] = []
    while True:
        final = {name: renames.get(name, name) for name in used}
        counts: dict[str, int] = {}
        for name in final.values():
            counts[name] = counts.get(name, 0) + 1
        clashing = [old for old in sorted(renames) if counts.get(renames[old], 0) > 1]
        if not clashing:
            return renames, warnings
        # a net that keeps its old name can clash in turn, hence the loop
        for old in clashing:
            warnings.append(f"net {old!r} not renamed: another net is also "
                            f"named {renames.pop(old)!r}")


def _apply_board_net_names(board, renames: dict[str, str]) -> tuple[int, list[str]]:
    """Rename nets by reassigning every item on them, as one undo step.

    The API has no "rename net" call. A net exists by name: assigning an item to
    a name KiCad doesn't know creates it, and the emptied old net is dropped on
    save. Only `item.net` may be touched, never a pad's `number`.
    """
    footprints = list(board.get_footprints())
    others = [*board.get_tracks(), *board.get_vias(), *board.get_zones(),
              *board.get_shapes()]
    pads = [pad for fp in footprints for pad in fp.definition.pads]

    def net_name(item) -> str:
        net = getattr(item, "net", None)     # None on e.g. rule areas
        return net.name if net is not None else ""

    renames, warnings = _safe_renames(
        renames, {net_name(i) for i in pads + others} - {""})
    renamed: set[str] = set()

    def rename(item) -> bool:
        old = net_name(item)
        if old not in renames:
            return False
        net = item.net          # a copy; assigning it back is what takes effect
        net.name = renames[old]
        item.net = net
        renamed.add(old)
        return True

    # pads are saved through their footprint; the list forces every pad through
    changed = [fp for fp in footprints
               if any([rename(pad) for pad in fp.definition.pads])]
    changed += [item for item in others if rename(item)]
    if changed:
        commit = board.begin_commit()
        try:
            board.update_items(changed)
        except Exception:
            board.drop_commit(commit)
            raise
        board.push_commit(commit, "Apply wire numbers to net names")
    return len(renamed), warnings


def preview_wire_numbers(board, *, specs_path=None, out_dir=None,
                         stem=None, scheme=None, renumber=False,
                         overrides=None) -> tuple[Result, list, list]:
    """Compute the wire table without writing any file or touching the board.

    Returns (result, columns, rows) where rows are review-table dicts (endpoint
    `key`, `wire_no`, endpoints, specs, `notes`, ...) — what the interactive
    dialog displays between Generate rounds."""
    res = Result()
    out_dir, stem = _board_stem_and_dir(board, out_dir, stem)
    _source, _conn, harness, review_rows = _build_numbered_harness(
        board, specs_path, out_dir, stem, res,
        reclaim_net_name_numbers=True, scheme=scheme, renumber=renumber,
        overrides=overrides, dry_run=True)
    columns, rows = build_review_rows(harness, review_rows)
    return res, columns, rows


def apply_wire_names_to_board(board, *, specs_path=None,
                              out_dir=None, stem=None, scheme=None,
                              renumber=False, overrides=None) -> Result:
    res = Result()
    out_dir, stem = _board_stem_and_dir(board, out_dir, stem)
    _source, _conn, harness, review_rows = _build_numbered_harness(
        board, specs_path, out_dir, stem, res,
        reclaim_net_name_numbers=True, scheme=scheme, renumber=renumber,
        overrides=overrides)
    write_review(harness, res.review_path, review_rows)
    if res.review_path not in res.outputs:
        res.outputs.append(res.review_path)
    renames, rename_warnings = _wire_number_net_names(harness)
    res.warnings.extend(rename_warnings)
    changed, apply_warnings = _apply_board_net_names(board, renames)
    res.warnings.extend(apply_warnings)
    res.outputs.append(f"{changed} board net name(s) updated")
    return res


def generate_harness_docs(board, *, specs_path=None,
                          out_dir=None, stem=None, emit_wireviz=True,
                          render_wireviz=True, scheme=None,
                          renumber=False) -> Result:
    res = Result()
    out_dir, stem = _board_stem_and_dir(board, out_dir, stem)

    source, conn, harness, review_rows = _build_numbered_harness(
        board, specs_path, out_dir, stem, res,
        scheme=scheme, renumber=renumber)

    # 4) outputs, written next to the board
    csv_path = os.path.join(out_dir, f"{stem}_wirelist.csv")
    write_csv(harness, csv_path)
    res.outputs.append(csv_path)

    write_review(harness, res.review_path, review_rows)
    res.outputs.append(res.review_path)

    if emit_wireviz:
        try:
            from harness.emit import write_wireviz
            wv_path = os.path.join(out_dir, f"{stem}_harness.yaml")
            write_wireviz(harness, wv_path, components=conn.components)
            res.outputs.append(wv_path)
            if render_wireviz:
                try:
                    from harness.wireviz import render_wireviz as _render_wireviz
                    res.outputs.extend(_render_wireviz(wv_path))
                except Exception as e:
                    # The YAML is still written either way; say why the rendered
                    # diagram/BOM didn't appear so the default doesn't look broken.
                    if "Graphviz" in str(e) or "dot" in str(e):
                        res.warnings.append(
                            "WireViz diagram not rendered: Graphviz 'dot' not found. "
                            "Installing/importing the WireViz or Graphviz Python packages "
                            "is not enough by itself; rendering also needs the separate "
                            "Graphviz `dot` executable. Install Graphviz (graphviz.org), "
                            "restart KiCad so it receives the updated PATH, or set "
                            "KICAD_PANEL_TOOLS_DOT/GRAPHVIZ_DOT to the full `dot` path; "
                            "the WireViz YAML "
                            f"was written. Renderer detail: {e}")
                    else:
                        res.warnings.append(f"WireViz render skipped: {e}")
        except Exception as e:  # PyYAML absent -> skip, don't fail the CSV
            res.warnings.append(f"WireViz YAML skipped: {e}")

    # 5) panel wiring diagram (SVG) from board geometry; skipped when the
    #    board has nothing drawable (e.g. mocked boards without geometry)
    try:
        from harness.emit import write_panel_svg
        geo = source.load_geometry()
        if geo.footprints or geo.tracks:
            svg_path = os.path.join(out_dir, f"{stem}_panel.svg")
            write_panel_svg(harness, geo, svg_path)
            res.outputs.append(svg_path)
    except Exception as e:
        res.warnings.append(f"panel diagram skipped: {e}")

    return res
