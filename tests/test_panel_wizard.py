"""Panel-device footprint wizard: layout and the library generator always; the
protocol KiCad speaks with the wizard when kipy is installed."""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from kicad_plugin.panel_device_wizard import (  # noqa: E402
    PARAMETERS, device_from_values, layout_panel_device, split_labels)
from scripts import gen_panel_library  # noqa: E402

LIB = os.path.join(ROOT, "library", "panel_devices.pretty")
WIZARD = os.path.join(ROOT, "kicad_plugin", "panel_device_wizard.py")


def test_split_labels():
    assert split_labels("L1, L2 ,L3", 99) == ["L1", "L2", "L3"]
    assert split_labels("", 3) == ["1", "2", "3"]
    assert split_labels("", 2, start=4) == ["4", "5"]
    assert split_labels(None, 0) == []


def test_layout():
    dev = layout_panel_device(width_mm=45, height_mm=90,
                              top_labels=["L1", "L2", "L3"],
                              bottom_labels=["T1", "T2", "T3"])
    pads = {label: (x, y) for label, x, y in dev.pads}
    # top row 5mm below the top edge (y = -45+5 = -40mm), 10mm pitch centered
    assert pads["L1"] == (-10, -40) and pads["L2"] == (0, -40)
    assert pads["T3"] == (10, 40)
    assert {layer for layer, _w, _h in dev.outlines} == {"F.Fab", "F.SilkS"}

    defaults = {ident: default for ident, _l, _k, default, _m in PARAMETERS}
    assert [p[0] for p in device_from_values(defaults).pads] == list("123456")
    assert device_from_values(dict(defaults, draw_outline=False)).outlines == []


def test_committed_library_matches_generator():
    def shape(path):
        # ids and the generator stamp differ between tools; geometry must not
        with open(path, encoding="utf-8") as fh:
            return sorted(ln for ln in fh if "uuid" not in ln and "generator" not in ln)

    with tempfile.TemporaryDirectory() as td:
        gen_panel_library.main(td)
        assert sorted(os.listdir(td)) == sorted(os.listdir(LIB))
        for name in os.listdir(td):
            assert shape(os.path.join(td, name)) == shape(os.path.join(LIB, name)), name


def test_wizard_protocol():
    try:
        import kipy  # noqa: F401
    except ImportError:
        print("SKIP wizard protocol: kipy not installed")
        return False

    def run(*args):
        return json.loads(subprocess.run([sys.executable, WIZARD, *args], check=True,
                                         capture_output=True, text=True).stdout)

    info = run("--get-info", "--lang", "en")
    assert info["meta"]["name"] == "Panel device"
    assert [p["identifier"] for p in info["parameters"]] == [p[0] for p in PARAMETERS]

    params = info["parameters"]
    by_id = {p["identifier"]: p for p in params}
    by_id["name"]["string"]["value"] = "Contactor"
    by_id["width"]["int"]["value"] = 60_000_000
    by_id["top_labels"]["string"]["value"] = "L1,L2"
    got = run("--generate", "--params", json.dumps({"parameters": params}))
    assert got["status"] == "WGS_OK", got
    definition = got["content"]["definition"]
    assert definition["id"]["entry_name"] == "Contactor"
    items = definition["items"]
    assert [i["number"] for i in items if "number" in i] == ["L1", "L2", "3", "4", "5"]
    rect = [i for i in items if "shape" in i][0]["shape"]["rectangle"]
    assert rect["bottom_right"]["x_nm"] == "30000000"
    return True


if __name__ == "__main__":
    test_split_labels()
    test_layout()
    test_committed_library_matches_generator()
    ran = test_wizard_protocol()
    print("OK panel wizard: labels, layout, starter library%s" %
          (" + KiCad wizard protocol" if ran else " (wizard protocol skipped)"))
