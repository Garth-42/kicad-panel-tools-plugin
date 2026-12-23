"""Ingest connectivity + routed lengths from a KiCad PCB ('harness-as-board').

The board is a hand-placed view linked to the schematic netlist, and — uniquely
— its routed tracks have a measurable length, which becomes the wire cut length
that nothing else in the pipeline could supply.

Harness-concept mapping:

    board footprint   -> Component     (ref, value, custom fields)
    footprint pad     -> Node          (ref, pad number) attached to a net
    board net         -> Net           (code, name, netclass)
    tracks on a net   -> Net.length_mm (summed routed length, the cut length)

The board is a `kipy` Board: KiCad 11's IPC API, which replaced the `pcbnew`
Python module. Get one from `kicad_ipc.connect().get_board()` (the board open
in KiCad) or `kicad_ipc.open_board(path)` (a file, no window). Nothing here
imports kipy up front, so the mapping is unit-testable with plain stand-ins.
"""
from __future__ import annotations
import math

from .base import ConnectivitySource
from .kicad_ipc import project_net_classes
from ..model import (Connectivity, Component, Net, Node,
                     BoardGeometry, FootprintGeometry)

NM_PER_MM = 1_000_000


def _mm(nm) -> float:
    return nm / NM_PER_MM


def _xy(v) -> tuple[float, float]:
    return _mm(v.x), _mm(v.y)


class KicadBoardSource(ConnectivitySource):
    def __init__(self, board):
        self.board = board
        self.warnings: list[str] = []

    # ---- ConnectivitySource -------------------------------------------------
    def load(self) -> Connectivity:
        self.warnings = []
        conn = Connectivity()

        # 1) footprints -> Components; pads -> nodes grouped by net name
        nodes_by_net: dict[str, list[Node]] = {}
        kipy_nets: dict = {}
        for fp in self.board.get_footprints():
            ref = fp.reference_field.text.value
            conn.components[ref] = Component(
                ref=ref, value=fp.value_field.text.value,
                fields=self._footprint_fields(fp))
            for pad in fp.definition.pads:
                name = pad.net.name
                if not name:
                    continue  # unconnected pad
                nodes_by_net.setdefault(name, []).append(
                    Node(ref=ref, pin=str(pad.number)))
                kipy_nets.setdefault(name, pad.net)

        # 2) tracks -> summed routed length per net (the cut length); vias are
        #    a separate item type and have no length along the wire
        length_by_net: dict[str, float] = {}
        for trk in self.board.get_tracks():
            name = trk.net.name
            if name:
                length_by_net[name] = length_by_net.get(name, 0.0) + _mm(trk.length())

        # 3) net classes
        effective = (self.board.get_netclass_for_nets(list(kipy_nets.values()))
                     if kipy_nets else {})
        try:
            defined = project_net_classes(self.board)
        except Exception as e:
            defined = {}
            self.warnings.append("net class colors and track widths not read "
                                 f"from the board: {e}")

        # 4) assemble Nets
        for code, (name, nodes) in enumerate(nodes_by_net.items(), start=1):
            classes = self._class_names(effective.get(name))
            color, width = self._class_meta(classes, defined)
            conn.nets.append(Net(
                code=str(code),
                name=name,
                nodes=nodes,
                netclass=",".join(classes),
                length_mm=round(length_by_net[name], 3) if name in length_by_net else None,
                color=color,
                track_width_mm=width,
            ))
        return conn

    # ---- geometry (for the panel wiring-diagram emitter) ---------------------
    def load_geometry(self) -> BoardGeometry:
        """Extract drawable geometry: footprint outlines/pads, tracks, board
        edge, title block. All coordinates absolute board mm (KiCad reports
        footprint children in board coordinates)."""
        geo = BoardGeometry()

        for fp in self.board.get_footprints():
            ref = fp.reference_field.text.value
            x, y = _xy(fp.position)
            fg = FootprintGeometry(ref=ref, x=x, y=y,
                                   rot_deg=float(fp.orientation.degrees))
            by_layer: dict[str, list] = {}
            for shape in fp.definition.shapes:
                pl = _shape_polyline(shape)
                if pl:
                    by_layer.setdefault(_layer_name(shape), []).append(pl)
            # prefer the fab outline; fall back to silk if the footprint has none
            fg.outlines = by_layer.get("F.Fab") or by_layer.get("F.SilkS") or []
            for pad in fp.definition.pads:
                if pad.number:
                    px, py = _xy(pad.position)
                    fg.pads[str(pad.number)] = (px, py, _pad_dia_mm(pad))
            geo.footprints[ref] = fg

        for trk in self.board.get_tracks():
            geo.tracks.append((trk.net.name, _xy(trk.start), _xy(trk.end),
                               _mm(trk.width)))

        for shape in self.board.get_shapes():
            if _layer_name(shape) == "Edge.Cuts":
                pl = _shape_polyline(shape)
                if pl:
                    geo.edges.append(pl)

        tb = self.board.get_title_block_info()
        geo.title = {"title": tb.title, "rev": tb.revision,
                     "company": tb.company, "date": tb.date}
        return geo

    # ---- field/netclass access -----------------------------------------------
    @staticmethod
    def _footprint_fields(fp) -> dict:
        # plain footprint text shares this list but has no field name
        return {f.name: f.text.value for f in fp.texts_and_fields
                if getattr(f, "name", "")}

    @staticmethod
    def _class_names(effective) -> list[str]:
        """Every class a net belongs to, highest priority first, including the
        implicit Default — the same list KiCad's netlist export writes."""
        if effective is None:
            return []
        return list(effective.constituents or [effective.name])

    @staticmethod
    def _class_meta(class_names, defined) -> tuple[str, float | None]:
        """-> (color_hex, width_mm) from the classes the user assigned.

        Read from the classes as *defined*, never the effective one: that always
        carries Default's track width, which is PCB routing data, not a wire
        gauge."""
        color, width = "", None
        for name in class_names:
            nc = defined.get(name)
            if nc is None or name == "Default":
                continue
            if not color:
                color = _color_hex(nc.board_color)
            if width is None and nc.track_width:
                width = round(_mm(nc.track_width), 3)
        return color, width


def _layer_name(shape) -> str:
    from kipy.util.board_layer import canonical_name
    return canonical_name(shape.layer)


def _pad_dia_mm(pad) -> float:
    layers = pad.padstack.copper_layers
    if not len(layers):
        return 1.0
    size = layers[0].size
    return _mm(min(size.x, size.y))


def _shape_polyline(s):
    """Board shape -> [(x,y), ...] mm, or None. Arcs become 3-point chords and
    circles 24-gons; a bezier becomes its chord and ellipses are left out."""
    if hasattr(s, "top_left"):
        (ax, ay), (bx, by) = _xy(s.top_left), _xy(s.bottom_right)
        return [(ax, ay), (bx, ay), (bx, by), (ax, by), (ax, ay)]
    if hasattr(s, "radius_point"):
        cx, cy = _xy(s.center)
        px, py = _xy(s.radius_point)
        r = math.hypot(px - cx, py - cy)
        return [(cx + r * math.cos(t), cy + r * math.sin(t))
                for t in (i * math.tau / 24 for i in range(25))]
    if hasattr(s, "polygons"):
        pts = [_xy(n.point) for poly in list(s.polygons)[:1]
               for n in poly.outline.nodes if n.has_point]
        if pts and pts[0] != pts[-1]:
            pts.append(pts[0])
        return pts or None
    if hasattr(s, "mid"):
        return [_xy(s.start), _xy(s.mid), _xy(s.end)]
    if hasattr(s, "start"):
        return [_xy(s.start), _xy(s.end)]
    return None


def _color_hex(col) -> str:
    """kipy Color (0..1 channels) -> '#RRGGBB'; '' when unset or transparent."""
    if col is None or col.alpha == 0:
        return ""
    return "#%02X%02X%02X" % tuple(
        int(round(c * 255)) for c in (col.red, col.green, col.blue))
