"""Connecting to KiCad 11 through its IPC API (the `kipy` Python package).

`kipy` is imported lazily: the netlist route and the unit tests run without it.
"""
from __future__ import annotations
import os
from contextlib import contextmanager

# KiCad answers from its UI thread, so a busy editor can take a while. kipy's
# own default (2 s) is too short for a large panel.
TIMEOUT_MS = 20_000


def connect():
    """Connect to the KiCad that launched us, or else the one running on this
    machine (its API server must be enabled in Preferences > Plugins)."""
    from kipy import KiCad
    return KiCad(timeout_ms=TIMEOUT_MS)


@contextmanager
def _open_headless(path: str, doc_type_name: str):
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    from kipy import KiCad
    from kipy.proto.common.types import DocumentType
    with KiCad(headless=True, timeout_ms=TIMEOUT_MS) as kicad:
        kicad.open_document(path, DocumentType.Value(doc_type_name))
        yield kicad


@contextmanager
def open_board(path: str):
    """Open a .kicad_pcb in a private, windowless KiCad; yields the Board."""
    with _open_headless(path, "DOCTYPE_PCB") as kicad:
        yield kicad.get_board()


@contextmanager
def open_schematic(path: str):
    """Open a .kicad_sch in a private, windowless KiCad; yields the Schematic."""
    with _open_headless(path, "DOCTYPE_SCHEMATIC") as kicad:
        yield kicad.get_schematic()


def board_path(board) -> str:
    """Absolute path of an open board; '' if it was never saved."""
    doc = board.document
    if not (doc.board_filename and doc.project.path):
        return ""
    return os.path.join(doc.project.path, doc.board_filename)


def project_net_classes(board) -> dict:
    """{name: NetClass} exactly as defined in the project, i.e. without the
    values a net's *effective* class inherits from Default."""
    project = board.get_project()
    # KiCad 11.0.0-rc1 reports a board's project path without the trailing
    # separator that its own project lookup requires, and then answers "the
    # requested project is not open". (Schematics get it right.)
    ref = project.document.project
    if ref.path and ref.path[-1] not in "/\\":
        ref.path += "\\" if "\\" in ref.path else "/"
    return {nc.name: nc for nc in project.get_net_classes()}
