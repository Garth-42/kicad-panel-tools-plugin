"""The PCM zip must be a valid KiCad 11 API plugin.

PCM extracts plugins/ into 3rdparty/plugins/<identifier>/; KiCad then scans it
for a plugin.json, installs requirements.txt and runs each action's entrypoint
as a separate script. Unpack the zip the same way and check that everything
plugin.json points at is there and starts from the package, not the repo.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "build_pcm.py")],
                   check=True, stdout=subprocess.DEVNULL)
    with tempfile.TemporaryDirectory(prefix="pcm_pkg_") as tmp:
        with zipfile.ZipFile(os.path.join(ROOT, "dist", "harness_docs_pcm.zip")) as z:
            z.extractall(tmp)
        meta = json.load(open(os.path.join(tmp, "metadata.json"), encoding="utf-8"))
        version = meta["versions"][0]
        assert version["runtime"] == "ipc", "without it PCM assumes a pcbnew plugin"
        assert version["kicad_version"] == "11.0"
        pyproject = open(os.path.join(ROOT, "pyproject.toml"), encoding="utf-8").read()
        assert f'version = "{version["version"]}"' in pyproject, "versions out of step"

        plug = os.path.join(tmp, "plugins")
        manifest = json.load(open(os.path.join(plug, "plugin.json"), encoding="utf-8"))
        assert manifest["identifier"] == meta["identifier"]
        actions = {a["identifier"]: a for a in manifest["actions"]}
        assert set(actions) == {"harness-docs", "wire-numbers", "panel-device-wizard"}
        for ident, action in actions.items():
            for path in [action["entrypoint"], *action.get("icons-light", [])]:
                assert os.path.isfile(os.path.join(plug, path)), path
            assert "args" not in action, "KiCad 11.0.0-rc1 puts args before the script"
            if ident != "panel-device-wizard":
                assert action["show-button"] and action["scopes"] == ["pcb"]
                assert action["icons-light"], "a toolbar button needs an icon"

        # an exact pin: nightlies change the API without notice
        reqs = open(os.path.join(plug, "requirements.txt"), encoding="utf-8").read()
        assert re.search(r"^kicad-python(-nightly)?[=>]=\S+$", reqs, re.M), reqs

        # packages resolve from the unpacked folder, from any working directory
        out = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, sys.argv[1]);"
             "import kicad_plugin.core, harness; print(harness.__file__)", plug],
            cwd=tmp, check=True, capture_output=True, text=True).stdout.strip()
        assert os.path.realpath(out).startswith(os.path.realpath(plug)), out

    print("OK pcm package is a complete KiCad 11 API plugin")


if __name__ == "__main__":
    main()
