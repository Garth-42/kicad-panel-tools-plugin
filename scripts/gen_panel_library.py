#!/usr/bin/env python3
"""Regenerate library/panel_devices.pretty from layout_panel_device().

    python3 scripts/gen_panel_library.py [output folder]

The generated .kicad_mod files are committed, so end users never run this;
it exists so the starter library stays reproducible from one parametric
source of truth. KiCad 11's API can't save a footprint to a library, so this
writes the footprint format itself; tests/test_integration_kicad.py has KiCad
load the result.
"""
import os
import sys
import uuid

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from kicad_plugin.panel_device_wizard import layout_panel_device  # noqa: E402

LIB = os.path.join(ROOT, "library", "panel_devices.pretty")

# name, width, height, top labels, bottom labels, extras
DEVICES = [
    ("Contactor_45x90",       45, 90, ["L1", "L2", "L3", "A1"],
                                       ["T1", "T2", "T3", "A2"], {}),
    ("Breaker_1P_18x90",      18, 90, ["1"], ["2"], {}),
    ("Breaker_2P_36x90",      36, 90, ["1", "3"], ["2", "4"], {}),
    ("PSU_24V_78x93",         78, 93, ["L", "N", "PE"],
                                       ["V+", "V+", "V-", "V-"],
     {"bottom_pitch_mm": 12.0}),
    ("Motor_3ph_TB_80x80",    80, 80, ["U", "V", "W", "PE"], [],
     {"top_pitch_mm": 15.0, "inset_mm": 12.0}),
    # feed-through terminal strip: same circuit top and bottom, so the pad
    # numbers repeat on both rows on purpose
    ("TerminalStrip_12x5mm",  62, 42, [str(i) for i in range(1, 13)],
                                       [str(i) for i in range(1, 13)],
     {"top_pitch_mm": 5.0, "bottom_pitch_mm": 5.0, "pad_mm": 2.5,
      "inset_mm": 6.0}),
]


def footprint_text(name, dev) -> str:
    """PanelDevice -> .kicad_mod text (KiCad 10 format, which 11 reads)."""
    count = 0

    def uid():
        # derived from the name, so regenerating doesn't churn the files
        nonlocal count
        count += 1
        return uuid.uuid5(uuid.NAMESPACE_URL, f"panel_devices/{name}/{count}")

    def prop(key, text, y, layer, hide=False):
        return (f'\t(property "{key}" "{text}"\n\t\t(at 0 {y:g} 0)\n'
                f'\t\t(layer "{layer}")\n' + ("\t\t(hide yes)\n" if hide else "") +
                f'\t\t(uuid "{uid()}")\n'
                '\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1.27 1.27)\n\t\t\t)\n\t\t)\n\t)\n')

    out = [f'(footprint "{name}"\n\t(version 20260206)\n'
           '\t(generator "gen_panel_library")\n\t(generator_version "10.0")\n'
           '\t(layer "F.Cu")\n',
           prop("Reference", "REF**", -dev.text_y, "F.SilkS"),
           prop("Value", name, dev.text_y, "F.Fab"),
           prop("Datasheet", "", 0, "F.Fab", hide=True),
           prop("Description", "", 0, "F.Fab", hide=True),
           '\t(attr smd board_only exclude_from_pos_files)\n'
           '\t(duplicate_pad_numbers_are_jumpers no)\n']
    for layer, w, h in dev.outlines:
        out.append(f'\t(fp_rect\n\t\t(start {-w:g} {-h:g})\n\t\t(end {w:g} {h:g})\n'
                   f'\t\t(stroke\n\t\t\t(width {dev.line_mm:g})\n\t\t\t(type default)\n\t\t)\n'
                   f'\t\t(fill no)\n\t\t(layer "{layer}")\n\t\t(uuid "{uid()}")\n\t)\n')
    for label, x, y in dev.pads:
        out.append(f'\t(pad "{label}" smd circle\n\t\t(at {x:g} {y:g})\n'
                   f'\t\t(size {dev.pad_mm:g} {dev.pad_mm:g})\n'
                   f'\t\t(layers "F.Cu" "F.Mask")\n\t\t(uuid "{uid()}")\n\t)\n')
    out.append('\t(embedded_fonts no)\n)\n')
    return "".join(out)


def main(out_dir=LIB):
    os.makedirs(out_dir, exist_ok=True)
    for name, w, h, top, bottom, extra in DEVICES:
        dev = layout_panel_device(width_mm=w, height_mm=h, top_labels=top,
                                  bottom_labels=bottom, **extra)
        with open(os.path.join(out_dir, f"{name}.kicad_mod"), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write(footprint_text(name, dev))
        print(f"  {name}: {len(dev.pads)} pads")
    print(f"library -> {os.path.normpath(out_dir)}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
