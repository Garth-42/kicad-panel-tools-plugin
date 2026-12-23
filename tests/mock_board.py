"""Minimal stand-in for the kipy Board surface the adapter touches.
Lets us prove the footprint/pad/track/net/length mapping without KiCad or kipy.

Like kipy, `item.net` hands out a COPY: changing its name has no effect until
the net is assigned back and the item is passed to update_items().
"""
from types import SimpleNamespace as NS

MM = 1_000_000  # nm per mm


class Net:
    def __init__(self, name): self.name = name


class _Item:
    def __init__(self, net): self._net = net
    @property
    def net(self): return Net(self._net)
    @net.setter
    def net(self, net): self._net = net.name


class Pad(_Item):
    def __init__(self, number, net):
        super().__init__(net)
        self.number = number
        self.position = NS(x=0, y=0)
        self.padstack = NS(copper_layers=[])


class Track(_Item):
    def __init__(self, net, length_nm):
        super().__init__(net)
        self._len = length_nm
        self.width = 0
        self.start, self.end = NS(x=0, y=0), NS(x=length_nm, y=0)
    def length(self): return self._len


class Via(_Item):
    pass


def _field(name, text): return NS(name=name, text=NS(value=text))


def _footprint(ref, value, fields, pads):
    r, v = _field("Reference", ref), _field("Value", value)
    return NS(reference_field=r, value_field=v,
              texts_and_fields=[r, v] + [_field(*kv) for kv in fields.items()],
              position=NS(x=0, y=0), orientation=NS(degrees=0),
              definition=NS(pads=pads, shapes=[]))


def _netclass(name, color=None, width=None, constituents=None):
    color = NS(red=color[0], green=color[1], blue=color[2], alpha=1.0) if color else None
    return NS(name=name, board_color=color, track_width=width, constituents=constituents)


class _Project:
    def __init__(self, path, classes):
        self.document = NS(project=NS(path=path))
        self._classes = classes
    def get_net_classes(self):
        # KiCad 11.0.0-rc1: the lookup only matches with a trailing separator
        if not self.document.project.path.endswith("/"):
            raise RuntimeError("the requested project is not open")
        return self._classes


class Board:
    """`assignments` maps ORIGINAL net names to a class name; as in KiCad, a
    renamed net no longer matches and falls back to Default."""
    def __init__(self, footprints, tracks, vias=(), classes=(), assignments=None,
                 folder="/tmp/htest", filename="demo.kicad_pcb"):
        self.footprints, self.tracks, self.vias = footprints, list(tracks), list(vias)
        self.classes = [_netclass("Default", width=200_000), *classes]
        self.assignments = assignments or {}
        self.document = NS(board_filename=filename, project=NS(path=folder))
        self.log = []                       # begin / update / push / drop

    def get_footprints(self): return self.footprints
    def get_tracks(self): return self.tracks
    def get_vias(self): return self.vias
    def get_zones(self): return [NS(net=None)]      # e.g. a rule area
    def get_shapes(self): return []
    def get_title_block_info(self):
        return NS(title="", revision="", company="", date="")
    def get_project(self): return _Project(self.document.project.path, self.classes)

    def get_netclass_for_nets(self, nets):
        out = {}
        for net in nets:
            cls = self.assignments.get(net.name)
            # the effective class inherits Default's width; never a wire gauge
            out[net.name] = (_netclass(f"Effective for net: {net.name}", width=200_000,
                                       constituents=[cls, "Default"])
                             if cls else self.classes[0])
        return out

    def begin_commit(self): self.log.append("begin"); return "commit"
    def update_items(self, items): self.log.append(("update", len(items)))
    def push_commit(self, commit, message=""): self.log.append("push")
    def drop_commit(self, commit): self.log.append("drop")


def pad_numbers(board):
    return [p.number for fp in board.get_footprints() for p in fp.definition.pads]


def pad_nets(board):
    return [p.net.name for fp in board.get_footprints()
            for p in fp.definition.pads if p.net.name]


def sample_board():
    footprints = [
        _footprint("X1", "Terminal_3", {},
                   [Pad("1", "/W1_U"), Pad("2", "/W1_V"), Pad("3", "/CTRL_A1")]),
        _footprint("-M1", "Motor_3ph", {"MPN": "ABB-M3"},
                   [Pad("U", "/W1_U"), Pad("V", "/W1_V"), Pad("PE", "")]),
        _footprint("-KM1", "Contactor", {}, [Pad("A1", "/CTRL_A1")]),
    ]
    tracks = [
        Track("/W1_U", 300*MM), Track("/W1_U", 20*MM),   # 320 mm total
        Track("/W1_V", 305*MM),
        Track("/CTRL_A1", 450*MM),
    ]
    return Board(
        footprints, tracks, vias=[Via("/CTRL_A1")],
        classes=[_netclass("14AWG_BN"), _netclass("14AWG_BK"),
                 _netclass("18AWG_BU", color=(1.0, 0.0, 0.0), width=int(1.5*MM))],
        assignments={"/W1_U": "14AWG_BN", "/W1_V": "14AWG_BK", "/CTRL_A1": "18AWG_BU"})
