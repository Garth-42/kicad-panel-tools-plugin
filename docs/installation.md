# Installation

There are two independent front ends. Most people want the **plugin**; the CLI
is useful for CI, scripting, or schematics without footprints.

## The plugin (board route)

Needs **KiCad 11** (tested on 11.0.0-rc1). KiCad 11 removed the Python module
that plugins used before, so this version doesn't run on KiCad 10 or older.

**First, turn on the API:** in KiCad, open **Preferences → Preferences… →
Plugins** and tick **Enable KiCad API**. It is off by default, and the toolbar
buttons don't appear without it.

### Option A — Plugin and Content Manager (recommended)

1. Grab the package zip — download the **harness-docs-pcm** artifact from the
   repo's CI (the downloaded `harness-docs-pcm.zip` is the installable
   package as-is), or build `dist/harness_docs_pcm.zip` yourself with
   `python3 scripts/build_pcm.py`.
2. In KiCad's project manager: **Plugin and Content Manager →
   Install from File…** and pick the zip.
3. Restart KiCad. On the first start it downloads the Python packages listed in
   `requirements.txt` into a private environment for the plugin, so this needs
   an internet connection and can take a minute or two. The buttons appear when
   it is done.

### Option B — run from a clone

Clone (or symlink) this repository into KiCad's plugins folder and restart
KiCad:

| System | Folder |
|---|---|
| Linux | `~/.local/share/kicad/11.0/plugins/` |
| Windows | `Documents\KiCad\11.0\plugins\` |
| macOS | `~/Documents/KiCad/11.0/plugins/` |

### What you get

- Two buttons in the PCB editor toolbar: **Generate harness docs** and
  **Generate wire numbers**.
- The **Panel device** wizard in the Footprint Editor.

### If the buttons don't appear or do nothing

- Check that the API is enabled (see above) and restart KiCad.
- A warning icon at the bottom right of the PCB editor means an action failed;
  click it for the message.
- On Linux distributions that wxPython has no ready-made package for, install
  your distribution's own (`python3-wxgtk4.0` on Debian and Ubuntu).
- On Linux, if the message mentions `libSDL2`, install that library
  (`libsdl2-2.0-0` on Debian and Ubuntu).

## The CLI (netlist route)

Needs Python ≥ 3.10.

From the repo root, with KiCad 11 and `pip install -r requirements.txt`:

```
python -m harness design.kicad_sch --specs harness_specs.yaml --csv design_wirelist.csv
```

Without those, export a netlist (any recent KiCad) and pass that instead:

```
kicad-cli sch export netlist --format kicadxml -o design.net.xml design.kicad_sch
python -m harness design.net.xml --specs harness_specs.yaml --csv design_wirelist.csv
```

Either way your net-class assignments come along, so wire types work on this
route too. Lengths don't — only the routed board knows those.

## Rendering diagrams

The plugin now bundles a WireViz-compatible renderer for the YAML it emits, so
**Generate harness docs** can write `*_harness.svg`, `.html`, and `.bom.tsv`
without installing the upstream WireViz Python package or Graphviz. If Graphviz
`dot` is available, the plugin also writes `*_harness.png` and uses Graphviz for
the SVG layout.

```
# Optional: install the full upstream WireViz CLI; the plugin uses it when found.
pip install wireviz
wireviz design_harness.yaml  # -> .png, .svg, .html, .bom.tsv
```
