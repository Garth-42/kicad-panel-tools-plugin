# harness_engine

Generate wire-harness manufacturing docs from a KiCad design: a point-to-point
**wire list** (CSV), a **WireViz** harness diagram/BOM, and a **panel wiring
diagram** (SVG) drawn from the board itself — device outlines, wire-colored
runs, wire-number flags. The schematic/board stays the single source of truth;
the docs are generated, never hand-maintained.

Also in the box: a KiCad **project template** for 1:1 panel layouts (net
classes as wire types, colored/width-scaled tracks), the **Panel device**
footprint wizard + starter library for fast 2D device footprints, persistent
wire numbers, and a **PCM package** (`scripts/build_pcm.py`) for one-click
install. Needs **KiCad 11** (tested on 11.0.0-rc1).

## Docs

**User guide** (GitHub Pages site, source in `docs/`):
[index](docs/index.md) · [installation](docs/installation.md) ·
[KiCad project setup / naming conventions](docs/kicad-setup.md) ·
[exporting CSV & WireViz](docs/exporting.md).
To host it: repo **Settings → Pages → Deploy from a branch → `main` + `/docs`**.

Developer docs:

- **`CLAUDE.md`** — architecture, conventions, testing, and the tested-vs-unverified matrix.
  Start here (also the Claude Code context file).
- **`docs/SPEC_SCHEMA.md`** — full `harness_specs.yaml` reference.
- **`docs/FREECAD_ROADMAP.md`** — the planned 3D / cut-length / formboard expansion.
- **`kicad_plugin/README.md`** — how the KiCad plugin is put together.

## Two ways to run

**Board route** (KiCad 11 plugin) — needs footprints; the only route that yields real
cut lengths. [Install it](docs/installation.md), then use the **Generate harness docs**
and **Generate wire numbers** buttons in the PCB editor. Outputs land next to the board.

**Schematic route** (CLI) — no footprints needed; everything except length:

```
python -m harness design.kicad_sch --specs harness_specs.yaml --numbering group --wireviz out.yaml
```

It also accepts an exported netlist XML, which needs no KiCad 11 and no packages.

Board run without the KiCad window (from the repo root):

```
python -m kicad_plugin path/to/board.kicad_pcb
```

Both routes keep wire numbers stable across re-exports via `wire_numbers.json`
(written next to the board / netlist — commit it with the design). CLI:
`--numbers PATH` to relocate it, `--no-persist` to disable.

## Install

```
pip install -r requirements.txt        # KiCad API library, wxPython, PyYAML
```
Only needed outside KiCad: the plugin's packages are installed by KiCad itself. The
API library is pinned to a nightly build for now, because the released version can't read
schematics yet; `requirements.txt` says when to change that.

## Tests

```
for t in tests/test_*.py; do python3 "$t"; done
```

## Quick mental model

`ingest/ (KiCad 11 API or netlist) -> engine (Connectivity + harness_specs.yaml) -> emit (CSV / WireViz)`.
Wire type comes from KiCad **net classes**; multi-conductor cables from **named group buses**
(`W5{L1 L2 L3}` -> nets `W5.L1…`); cut length from **routed track length**. See `CLAUDE.md`.
