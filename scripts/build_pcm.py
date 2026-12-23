#!/usr/bin/env python3
"""Build the KiCad Plugin-and-Content-Manager (PCM) package.

    python3 scripts/build_pcm.py        ->  dist/harness_docs_pcm.zip

Zip layout (what PCM expects):
    metadata.json
    resources/icon.png
    plugins/plugin.json          what KiCad 11 scans for: actions, buttons, wizard
    plugins/requirements.txt     installed by KiCad into the plugin's environment
    plugins/kicad_plugin/...     entry points and dialogs
    plugins/harness/...          engine (incl. vendored yaml fallback)

plugins/ mirrors the repo root, so a clone (or symlink) of the repo inside
KiCad's plugins folder runs exactly the same files as the package.

Install: KiCad -> Plugin and Content Manager -> Install from File...
"""
import json
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist")
OUT = os.path.join(DIST, "harness_docs_pcm.zip")

SKIP_DIRS = {"__pycache__"}
SKIP_EXT = {".pyc"}


def _add_tree(z, src_dir, arc_prefix):
    for base, dirs, files in os.walk(src_dir):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            if os.path.splitext(f)[1] in SKIP_EXT:
                continue
            full = os.path.join(base, f)
            rel = os.path.relpath(full, src_dir)
            z.write(full, os.path.join(arc_prefix, rel))


def main():
    meta_path = os.path.join(ROOT, "pcm", "metadata.json")
    with open(meta_path, encoding="utf-8") as fh:
        version = json.load(fh)["versions"][0]["version"]    # validates JSON

    os.makedirs(DIST, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(meta_path, "metadata.json")
        z.write(os.path.join(ROOT, "pcm", "icon.png"), "resources/icon.png")
        for name in ("plugin.json", "requirements.txt"):
            z.write(os.path.join(ROOT, name), f"plugins/{name}")
        for package in ("kicad_plugin", "harness"):
            _add_tree(z, os.path.join(ROOT, package), f"plugins/{package}")
        count = len(z.namelist())

    size_kb = os.path.getsize(OUT) // 1024
    print(f"{os.path.relpath(OUT, ROOT)}  v{version}  ({count} files, {size_kb} KiB)")


if __name__ == "__main__":
    main()
