"""'Panel device' footprint wizard: 2D device representations in one minute.

Panel gear (contactors, breakers, PSUs, terminal strips) rarely has KiCad
footprints, which makes the harness-as-board workflow feel like a blank page.
Nearly all of it is: a rectangle W x H with one or two rows of terminals at
some pitch. This wizard generates exactly that — body outline on F.Fab (+ a
silkscreen box), named terminal pads top/bottom — from a handful of numbers.

It appears in the footprint editor's wizard list as "Panel device" (declared in
plugin.json with the `footprint_wizard` scope). KiCad runs this file as a
script: once with --get-info for the parameters, then with --generate for each
preview, and reads JSON from stdout — so nothing here may print anything else.
Terminal labels are free text ("L1,L2,L3,A1"), so contactor/breaker naming just
works. Untick "draw outline" to overlay artwork imported from a datasheet image
instead (Image Converter).

`layout_panel_device()` is the KiCad-free core, shared with
scripts/gen_panel_library.py (the starter library) and the tests.
"""
from __future__ import annotations
from dataclasses import dataclass, field

SILK_GROW_MM = 0.3       # silkscreen box sits this far outside the body
TEXT_GAP_MM = 3.0        # reference above / value below the body


@dataclass
class PanelDevice:
    """Footprint-local geometry in mm, body centered on the origin."""
    height_mm: float
    outlines: list = field(default_factory=list)  # (layer, half_w, half_h)
    pads: list = field(default_factory=list)      # (label, x, y)
    pad_mm: float = 4.0
    line_mm: float = 0.15

    @property
    def text_y(self) -> float:
        """Reference goes at -text_y, value at +text_y."""
        return self.height_mm / 2 + TEXT_GAP_MM


def split_labels(text, count, start=1) -> list[str]:
    """'L1,L2,L3' -> labels; empty text -> ['<start>', ...] numeric run."""
    labels = [t.strip() for t in (text or "").split(",") if t.strip()]
    if labels:
        return labels
    return [str(start + i) for i in range(max(count, 0))]


def layout_panel_device(*, width_mm, height_mm, top_labels=(), bottom_labels=(),
                        top_pitch_mm=10.0, bottom_pitch_mm=10.0,
                        pad_mm=4.0, inset_mm=5.0, draw_outline=True) -> PanelDevice:
    """Lay out a device body + terminal pads.

    The top terminal row sits `inset_mm` below the top edge, the bottom row
    above the bottom edge. Rows are centered horizontally at their pitch.
    """
    dev = PanelDevice(height_mm=height_mm, pad_mm=pad_mm)
    if draw_outline:
        for layer, grow in (("F.Fab", 0.0), ("F.SilkS", SILK_GROW_MM)):
            dev.outlines.append((layer, width_mm / 2 + grow, height_mm / 2 + grow))
    row_y = height_mm / 2 - inset_mm
    for labels, pitch, y in ((top_labels, top_pitch_mm, -row_y),
                             (bottom_labels, bottom_pitch_mm, row_y)):
        x0 = -pitch * (len(labels) - 1) / 2
        dev.pads += [(str(label), x0 + i * pitch, y)
                     for i, label in enumerate(labels)]
    return dev


def build_footprint(dev: PanelDevice, name: str):
    """PanelDevice -> kipy FootprintInstance. Pads are circular SMD on F.Cu:
    wiring attach points, nothing is soldered."""
    from kipy.board_types import (BoardLayer, BoardRectangle, Field,
                                  FootprintInstance, Pad, PadStackShape, PadType)
    from kipy.geometry import Vector2
    from kipy.proto.board.board_types_pb2 import FootprintMountingStyle
    from kipy.util.board_layer import layer_from_canonical_name
    from kipy.util.units import from_mm

    fp = FootprintInstance()
    fp.layer = BoardLayer.BL_F_Cu
    fp.definition.id.name = name
    fp.attributes.mounting_style = FootprintMountingStyle.FMS_SMD

    for prop, label, text, y, layer in (
            ("reference_field", "Reference", "REF**", -dev.text_y, BoardLayer.BL_F_SilkS),
            ("value_field", "Value", name, dev.text_y, BoardLayer.BL_F_Fab)):
        f = Field()
        f.name = label
        f.text.value = text
        f.text.position = Vector2.from_xy_mm(0, y)
        f.text.attributes.size = Vector2.from_xy_mm(1.27, 1.27)
        f.layer = layer
        f.visible = True
        setattr(fp, prop, f)

    for layer, half_w, half_h in dev.outlines:
        rect = BoardRectangle()
        rect.layer = layer_from_canonical_name(layer)
        rect.top_left = Vector2.from_xy_mm(-half_w, -half_h)
        rect.bottom_right = Vector2.from_xy_mm(half_w, half_h)
        rect.attributes.stroke.width = from_mm(dev.line_mm)
        fp.definition.add_item(rect)

    for label, x, y in dev.pads:
        pad = Pad()
        pad.number = label
        pad.pad_type = PadType.PT_SMD
        pad.position = Vector2.from_xy_mm(x, y)
        pad.padstack.layers = [BoardLayer.BL_F_Cu, BoardLayer.BL_F_Mask]
        copper = pad.padstack.copper_layer(BoardLayer.BL_F_Cu)
        copper.shape = PadStackShape.PSS_CIRCLE
        copper.size = Vector2.from_xy_mm(dev.pad_mm, dev.pad_mm)
        fp.definition.add_item(pad)
    return fp


# identifier, label, kind, default, minimum
PARAMETERS = [
    ("name", "Name", "string", "DIN_Device", None),
    ("width", "Width", "mm", 45.0, 2),
    ("height", "Height", "mm", 90.0, 2),
    ("draw_outline", "Draw outline", "bool", True, None),
    ("top_count", "Top count", "int", 3, 0),
    ("top_labels", "Top labels", "string", "", None),
    ("top_pitch", "Top pitch", "mm", 10.0, 1),
    ("bottom_count", "Bottom count", "int", 3, 0),
    ("bottom_labels", "Bottom labels", "string", "", None),
    ("bottom_pitch", "Bottom pitch", "mm", 10.0, 1),
    ("pad_diameter", "Pad diameter", "mm", 4.0, 0.5),
    ("edge_inset", "Edge inset", "mm", 5.0, 0),
]
_BODY = {"name", "width", "height", "draw_outline"}


def device_from_values(v: dict) -> PanelDevice:
    """Wizard parameter values (lengths in mm) -> layout."""
    top = split_labels(v["top_labels"], v["top_count"], start=1)
    bottom = split_labels(v["bottom_labels"], v["bottom_count"], start=len(top) + 1)
    return layout_panel_device(
        width_mm=v["width"], height_mm=v["height"],
        top_labels=top, bottom_labels=bottom,
        top_pitch_mm=v["top_pitch"], bottom_pitch_mm=v["bottom_pitch"],
        pad_mm=v["pad_diameter"], inset_mm=v["edge_inset"],
        draw_outline=v["draw_outline"])


def make_wizard():
    from kipy.util.units import from_mm, to_mm
    from kipy.wizards import (WizardBase, WizardContentType, WizardInfo,
                              WizardParameter, WizardParameterCategory as Cat,
                              WizardParameterDataType as Type)
    types = {"mm": Type.WPDT_DISTANCE, "int": Type.WPDT_INTEGER,
             "bool": Type.WPDT_BOOL, "string": Type.WPDT_STRING}

    class PanelDeviceWizard(WizardBase):
        def __init__(self):
            super().__init__(description=__doc__.splitlines()[0])

        def build_wizard_info(self):
            info = WizardInfo()
            info.meta.identifier = "panel-device"
            info.meta.name = "Panel device"
            info.meta.description = (
                "Rectangular panel device (contactor, breaker, PSU, terminal "
                "strip) with named terminal rows, for 1:1 panel wiring layouts")
            info.meta.types_generated = [WizardContentType.WCT_FOOTPRINT]
            params = []
            for ident, label, kind, default, minimum in PARAMETERS:
                to_kicad = from_mm if kind == "mm" else (lambda x: x)
                params.append(WizardParameter.create(
                    ident, label,
                    Cat.WPC_PACKAGE if ident in _BODY else Cat.WPC_PADS,
                    types[kind], to_kicad(default),
                    min_value=None if minimum is None else to_kicad(minimum)))
            info.parameters = params
            return info

        def build_generated_content(self, parameters=None):
            values = {ident: default for ident, _l, _k, default, _m in PARAMETERS}
            kinds = {ident: kind for ident, _l, kind, _d, _m in PARAMETERS}
            for p in parameters or []:
                if p.identifier in values and p.value is not None:
                    values[p.identifier] = (to_mm(p.value) if kinds[p.identifier] == "mm"
                                            else p.value)
            return build_footprint(device_from_values(values), values["name"])

    return PanelDeviceWizard()


if __name__ == "__main__":
    make_wizard().run()
