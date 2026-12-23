"""Ingest connectivity from a schematic open in KiCad 11, over the IPC API.

KiCad itself resolves the netlist (hierarchy, multi-unit symbols, buses, power
symbols, unsaved edits included); we ask it for the same XML that `kicad-cli sch
export netlist` writes and hand that to KicadNetlistSource. The API's direct
`get_netlist()` lists only drawing-item ids per net, without pin numbers or net
classes, so rebuilding the netlist from it would duplicate KiCad's own logic.

Like the netlist file, a schematic has no wire lengths; only a board does.
"""
from __future__ import annotations
import os
import tempfile

from .base import ConnectivitySource
from .kicad_netlist import KicadNetlistSource
from ..model import Connectivity


class KicadSchematicSource(ConnectivitySource):
    def __init__(self, schematic):
        """`schematic` is a kipy Schematic (see kicad_ipc.connect/open_schematic)."""
        self.schematic = schematic

    def load(self) -> Connectivity:
        from kipy.proto.schematic.schematic_jobs_pb2 import SNF_KICAD_XML
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "netlist.xml")
            result = self.schematic.export_netlist(path, SNF_KICAD_XML)
            if not os.path.exists(path):
                raise RuntimeError(f"KiCad did not export the netlist: {result.message}")
            return KicadNetlistSource(path).load()
