# KiCad 11 plugin

Two PCB editor toolbar buttons, **Generate harness docs** and **Generate wire
numbers**, and the **Panel device** footprint wizard. User guide:
[installation](../docs/installation.md), [exporting](../docs/exporting.md),
[drawing the panel](../docs/panel-layout.md).

KiCad finds the plugin through [`plugin.json`](../plugin.json) in the repo root,
installs [`requirements.txt`](../requirements.txt) into a private Python
environment, and starts one of these scripts per click. They talk to KiCad over
its IPC API.

| File | Role |
|---|---|
| `run_harness_docs.py`, `run_wire_numbers.py` | what each button starts |
| `actions.py` | connects to KiCad, runs the action, shows errors |
| `wire_numbers_dialog.py`, `review_dialog.py` | dialogs (wxPython) |
| `core.py` | the work itself; no GUI, tested with a mock board |
| `panel_device_wizard.py` | footprint wizard, started by KiCad directly |
| `__main__.py` | the docs action without the KiCad window |

Without the window, from the repo root:

    pip install -r requirements.txt
    python -m kicad_plugin path/to/board.kicad_pcb
