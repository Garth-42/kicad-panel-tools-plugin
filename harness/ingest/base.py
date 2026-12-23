"""The swap point. Any connectivity source implements load() -> Connectivity.

  * KicadNetlistSource   -- an exported netlist file; needs no running KiCad
  * KicadSchematicSource -- the schematic open in KiCad 11, over the IPC API
  * KicadBoardSource     -- the board open in KiCad 11, over the IPC API

The engine depends only on this interface, so a new source (e.g. FreeCAD) is a
drop-in with zero changes above this layer.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from ..model import Connectivity


class ConnectivitySource(ABC):
    @abstractmethod
    def load(self) -> Connectivity:
        ...
