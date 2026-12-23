"""The toolbar actions. KiCad starts run_<action>.py in the plugin's own Python
environment (see plugin.json) and passes the API connection in the environment.

There is one script per button because KiCad 11.0.0-rc1 puts an action's `args`
from plugin.json before the script name, so Python can't find the script.

The dialogs therefore live in a separate process from KiCad: the editor stays
usable while one is open, and the board is re-read whenever numbers are applied.
"""
import os
import subprocess
import sys

# KiCad starts plain scripts, not a package; put the folder that holds the
# `kicad_plugin` and `harness` packages first (realpath resolves dev symlinks).
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

import wx  # noqa: E402

from harness.ingest.kicad_ipc import connect  # noqa: E402
from kicad_plugin.core import generate_harness_docs  # noqa: E402
from kicad_plugin.review_dialog import edit_review_csv  # noqa: E402
from kicad_plugin.wire_numbers_dialog import run_wire_numbers_dialog  # noqa: E402

TITLE = "Panel tools"


def _open_path(path):
    if not path:
        return
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def harness_docs(board):
    while _report(generate_harness_docs(board)) == "regenerate":
        pass


def _report(res):
    lines = [f"{res.wire_count} wires exported.", "", "Wrote:"]
    lines += [f"  {p}" for p in res.outputs]
    lines += ["", "Use Edit Review Table to change wire_no/notes here, or Open Review CSV for a spreadsheet.",
              "To tune the numbering rule interactively, run 'Generate wire numbers' instead."]
    if res.warnings:
        lines += ["", "Warnings:"] + [f"  {w}" for w in res.warnings]

    dlg = wx.Dialog(None, title="Harness docs",
                    style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
    panel = wx.Panel(dlg)
    text = wx.TextCtrl(panel, value="\n".join(lines),
                       style=wx.TE_MULTILINE | wx.TE_READONLY)
    edit_review = wx.Button(panel, label="Edit Review Table")
    open_review = wx.Button(panel, label="Open Review CSV")
    open_folder = wx.Button(panel, label="Open Folder")
    close = wx.Button(panel, wx.ID_OK, "Close")
    action = {"value": "close"}

    def edit_and_regenerate(_evt):
        if edit_review_csv(dlg, res.review_path):
            action["value"] = "regenerate"
            dlg.EndModal(wx.ID_OK)

    edit_review.Bind(wx.EVT_BUTTON, edit_and_regenerate)
    open_review.Bind(wx.EVT_BUTTON, lambda _evt: _open_path(res.review_path))
    open_folder.Bind(wx.EVT_BUTTON, lambda _evt: _open_path(os.path.dirname(res.review_path)))

    buttons = wx.BoxSizer(wx.HORIZONTAL)
    for button in (edit_review, open_review, open_folder):
        buttons.Add(button, 0, wx.RIGHT, 8)
    buttons.AddStretchSpacer()
    buttons.Add(close, 0)
    inner = wx.BoxSizer(wx.VERTICAL)
    inner.Add(text, 1, wx.EXPAND | wx.ALL, 10)
    inner.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
    panel.SetSizer(inner)
    dlg.SetSize((700, 420))
    dlg.Raise()
    dlg.ShowModal()
    dlg.Destroy()
    return action["value"]


def wire_numbers(board):
    run_wire_numbers_dialog(board)


def run(action):
    app = wx.App()  # noqa: F841  must stay referenced while dialogs are open
    try:
        with connect() as kicad:
            action(kicad.get_board())
    except Exception as e:
        # The user has no console, so a failure has to be shown to be seen.
        wx.MessageBox(f"{type(e).__name__}: {e}", TITLE, wx.OK | wx.ICON_ERROR)
        raise
