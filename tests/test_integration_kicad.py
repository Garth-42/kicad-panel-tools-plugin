"""Integration test against a REAL KiCad 11 — no mocks.

Talks to a windowless KiCad (`kicad-cli api-server`) over the IPC API. Skips
cleanly when kipy or KiCad 11 is absent; set KICAD_REQUIRED=1 (as CI does) to
fail instead, so a broken install can't pass as a skip.

The fixture (tests/fixtures/kicad10_panel/) is a real KiCad 10 project:
  * net classes 14AWG_BN (color swatch #996515, no width) and 16AWG_MOTOR
    (track width 1.31 mm, no color) — exercising "unset" both ways;
  * W5 group-bus nets (/W5.L1..L3) routed as L-shapes summing 15.7 mm each,
    the motor net routed at 49.442 mm, everything else unrouted;
  * harness_specs.yaml with defaults.gauge, classes, and a declared W5 cable —
    the exact configuration that exposed the precedence bug.
"""
import csv
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "kicad10_panel")
LIB = os.path.join(ROOT, "library", "panel_devices.pretty")


def _missing():
    try:
        import kipy  # noqa: F401
    except ImportError:
        return "kipy not installed (pip install -r requirements.txt)"
    cli = shutil.which("kicad-cli")
    if not cli:
        return "kicad-cli not found (install KiCad 11)"
    version = subprocess.run([cli, "version"], capture_output=True, text=True).stdout.strip()
    if int(re.match(r"\d*", version).group() or 0) < 11:
        return f"KiCad {version} is too old, need 11"
    return ""


_reason = _missing()
if _reason:
    if os.environ.get("KICAD_REQUIRED"):
        raise SystemExit(f"FAIL KiCad integration: {_reason}")
    print(f"SKIP KiCad integration: {_reason}")
    raise SystemExit(0)

from harness.ingest import (KicadBoardSource, KicadNetlistSource,  # noqa: E402
                            KicadSchematicSource)
from harness.ingest.kicad_ipc import board_path, open_board, open_schematic  # noqa: E402
from kicad_plugin.core import apply_wire_names_to_board, generate_harness_docs  # noqa: E402
from kicad_plugin.panel_device_wizard import (build_footprint,  # noqa: E402
                                              layout_panel_device)

SPECS = os.path.join(FIXTURE, "harness_specs.yaml")


def _copy_fixture(td):
    """KiCad writes project files next to what it opens; keep the repo clean."""
    work = os.path.join(td, "panel")
    shutil.copytree(FIXTURE, work)
    return os.path.join(work, "Untitled.kicad_pcb")


def _pad_state(board):
    return sorted((fp.reference_field.text.value, p.number, p.net.name)
                  for fp in board.get_footprints() for p in fp.definition.pads)


def check_connectivity(board):
    source = KicadBoardSource(board)
    conn = source.load()
    assert source.warnings == [], source.warnings
    nets = {n.name: n for n in conn.nets}

    assert sorted(conn.components) == ["J1", "J2", "J3", "J4", "J5", "J6"]
    assert conn.components["J1"].value == "Conn_01x03_Pin"
    assert "Description" in conn.components["J1"].fields

    # composite class membership, exactly as the netlist export reports it
    assert nets["/L1"].netclass == "14AWG_BN,Default"
    assert nets["Net-(J1-Pin_3)"].netclass == "16AWG_MOTOR,Default"
    assert nets["/W5.L1"].netclass == "Default"

    # color swatch: set on 14AWG_BN only
    assert nets["/L1"].color == "#996515", nets["/L1"].color
    assert nets["Net-(J1-Pin_3)"].color == ""
    assert nets["/W5.L1"].color == ""

    # track width: set on 16AWG_MOTOR only; Default's 0.2 mm must NOT leak in
    assert nets["Net-(J1-Pin_3)"].track_width_mm == 1.31
    assert nets["/L1"].track_width_mm is None
    assert nets["/W5.L1"].track_width_mm is None

    # routed length: summed per net; unrouted nets stay None
    for core in ("L1", "L2", "L3"):
        got = nets[f"/W5.{core}"].length_mm
        assert got is not None and abs(got - 15.7) < 0.01, got
    got = nets["Net-(J1-Pin_3)"].length_mm
    assert got is not None and abs(got - 49.442) < 0.01, got
    assert nets["/L1"].length_mm is None


def check_geometry(board):
    geo = KicadBoardSource(board).load_geometry()
    assert sorted(geo.footprints) == ["J1", "J2", "J3", "J4", "J5", "J6"]
    j1 = geo.footprints["J1"]
    assert j1.outlines, "expected fab/silk outline polylines"
    # pads and outlines share absolute board coordinates
    assert j1.pads["1"] == (156.85, 105.65, 0.6), j1.pads["1"]
    xs = [x for pl in j1.outlines for x, _y in pl]
    assert min(xs) < j1.x < max(xs)
    # 7 routed segments: 3 W5 cores x 2 (L-shapes) + 1 straight motor run
    assert len(geo.tracks) == 7, len(geo.tracks)
    assert {t[0] for t in geo.tracks} == {"/W5.L1", "/W5.L2", "/W5.L3", "Net-(J1-Pin_3)"}
    assert {round(t[3], 2) for t in geo.tracks} == {0.25}


def check_full_pipeline(board, td):
    res = generate_harness_docs(board, specs_path=SPECS, out_dir=td, stem="it")
    assert res.wire_count == 9, res.wire_count
    assert not res.warnings, res.warnings

    with open(os.path.join(td, "it_wirelist.csv"), newline="") as fh:
        rows = {r["net"]: r for r in csv.DictReader(fh)}

    # cable gauge beats defaults.gauge (the live '20 AWG vs 1.5 mm2' regression)
    for core, color in (("L1", "BN"), ("L2", "BK"), ("L3", "GY")):
        r = rows[f"/W5.{core}"]
        assert r["gauge"] == "1.5 mm2", r["gauge"]
        assert r["color"] == color
        assert r["wire_no"] == f"W5-{core}"
        assert r["length_mm"] == "15.7"
        assert r["jacket"] == "PVC" and r["shield"] == "yes"

    # board track width beats defaults.gauge ('leave it unset -> take from board')
    motor = rows["Net-(J1-Pin_3)"]
    assert motor["gauge"] == "1.31 mm", motor["gauge"]
    assert motor["length_mm"] == "49.4"

    # explicit class gauge/color beat board color swatch; unrouted -> blank length
    r = rows["/L1"]
    assert r["gauge"] == "14 AWG" and r["color"] == "BN"
    assert r["length_mm"] == ""

    # WireViz YAML and docs are emitted too. SVG/HTML/BOM come from the bundled
    # renderer even without Graphviz; PNG is added when Graphviz is available.
    assert any(p.endswith("it_harness.yaml") for p in res.outputs), res.outputs
    exts = {os.path.splitext(p)[1] for p in res.outputs}
    assert {".svg", ".html", ".tsv"} <= exts, res.outputs
    if shutil.which("dot"):
        assert ".png" in exts, res.outputs

    # panel wiring diagram emitted and well-formed, with wire colors + labels
    svg = open(os.path.join(td, "it_panel.svg")).read()
    ET.fromstring(svg)
    assert ">W5-L1<" in svg          # wire-number flag from the routed cable
    assert "#7B3F00" in svg          # BN core rendered in IEC brown

    # wire numbers persisted next to the outputs; a rerun is byte-identical
    assert any(p.endswith("wire_numbers.json") for p in res.outputs), res.outputs
    csv1 = open(os.path.join(td, "it_wirelist.csv")).read()
    generate_harness_docs(board, specs_path=SPECS, out_dir=td, stem="it")
    assert open(os.path.join(td, "it_wirelist.csv")).read() == csv1


def check_wizard_footprint(board):
    """KiCad must accept the wizard's footprint and give it back unchanged."""
    dev = layout_panel_device(width_mm=45, height_mm=90, top_labels=["L1", "L2"],
                              bottom_labels=["T1", "T2"])
    fp = board.create_items(build_footprint(dev, "Contactor"))[0]
    pads = {p.number: p for p in fp.definition.pads}
    assert sorted(pads) == ["L1", "L2", "T1", "T2"]
    assert (pads["L1"].position.x, pads["L1"].position.y) == (-5_000_000, -40_000_000)
    size = pads["L1"].padstack.copper_layers[0].size
    assert (size.x, size.y) == (4_000_000, 4_000_000)
    geo = KicadBoardSource(board).load_geometry().footprints["REF**"]
    assert geo.outlines == [[(-22.5, -45), (22.5, -45), (22.5, 45), (-22.5, 45),
                             (-22.5, -45)]], geo.outlines
    assert fp.value_field.text.value == "Contactor"
    board.remove_items(fp)


def test_board_route():
    with tempfile.TemporaryDirectory() as td:
        path = _copy_fixture(td)
        with open_board(path) as board:
            assert os.path.realpath(board_path(board)) == os.path.realpath(path)
            check_connectivity(board)
            check_geometry(board)
            check_full_pipeline(board, td)
            check_wizard_footprint(board)


def test_apply_wire_names_survives_reruns_and_saves():
    """Applying wire numbers renames nets and nothing else: pad numbers stay
    (KiCad drops a pad on save if its number collides with a sibling's), cable
    cores keep their identifying names, reruns and a save/reload are stable."""
    with tempfile.TemporaryDirectory() as td:
        path = _copy_fixture(td)
        # the fixture's own specs put every wire in a cable, and cabled wires
        # keep their net names; declare only the real multi-core cable here
        specs = os.path.join(td, "specs.yaml")
        with open(specs, "w", encoding="utf-8") as fh:
            fh.write("cables:\n  W5: { gauge: \"1.5 mm2\" }\n")

        def footprints(text):
            """The board file's footprints without their net names."""
            return re.sub(r'\(net "[^"]*"\)', "", text[text.index("(footprint "):])

        with open_board(path) as board:
            board.save()             # in KiCad 11's format, for a fair comparison
            before = open(path, encoding="utf-8").read()
            state0 = _pad_state(board)

            res = apply_wire_names_to_board(board, specs_path=specs)
            state1 = _pad_state(board)
            assert [s[:2] for s in state1] == [s[:2] for s in state0], "a pad changed"
            assert any("6 board net name" in o for o in res.outputs), res.outputs
            nets = {s[2] for s in state1}
            assert {"/W5.L1", "/W5.L2", "/W5.L3"} <= nets
            assert "/L1" not in nets and "Net-(J1-Pin_3)" not in nets
            # tracks moved along with their pads
            assert {t.net.name for t in board.get_tracks()} <= nets

            apply_wire_names_to_board(board, specs_path=specs)
            assert _pad_state(board) == state1, "second apply must change nothing"
            board.save()

        assert footprints(open(path, encoding="utf-8").read()) == footprints(before), \
            "renaming nets altered something else on the board"
        with open_board(path) as board:
            assert _pad_state(board) == state1, "save/reload lost a pad or a net"


def test_schematic_route():
    """The live schematic gives exactly what the exported netlist file gives."""
    with tempfile.TemporaryDirectory() as td:
        sch = os.path.splitext(_copy_fixture(td))[0] + ".kicad_sch"
        with open_schematic(sch) as schematic:
            live = KicadSchematicSource(schematic).load()
        xml = os.path.join(td, "it.net.xml")
        subprocess.run(["kicad-cli", "sch", "export", "netlist", "--format", "kicadxml",
                        "-o", xml, sch], check=True, capture_output=True)
        assert live == KicadNetlistSource(xml).load()
        nets = {n.name: n for n in live.nets}
        assert nets["/L1"].netclass == "14AWG_BN,Default", nets["/L1"].netclass

        # and through the command line
        out = os.path.join(td, "wires.csv")
        subprocess.run([sys.executable, "-m", "harness", sch, "--specs", SPECS,
                        "--csv", out], cwd=ROOT, check=True, capture_output=True)
        with open(out, newline="") as fh:
            assert len(list(csv.DictReader(fh))) == 9


def test_library_loads():
    """KiCad itself reads every starter footprint and keeps its pads."""
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.pretty")
        subprocess.run(["kicad-cli", "fp", "upgrade", "--force", "-o", out, LIB],
                       check=True, capture_output=True)
        assert sorted(os.listdir(out)) == sorted(os.listdir(LIB))
        for name in os.listdir(LIB):
            count = [open(os.path.join(d, name), encoding="utf-8").read().count("(pad ")
                     for d in (LIB, out)]
            assert count[0] == count[1] > 0, (name, count)


if __name__ == "__main__":
    test_board_route()
    test_apply_wire_names_survives_reruns_and_saves()
    test_schematic_route()
    test_library_loads()
    print("OK KiCad 11 integration: board and schematic over the IPC API, "
          "docs, net renames, wizard footprint, starter library")
