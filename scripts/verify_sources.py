"""Offline integrity gate. --audit also compares the complete local upstream Git trees."""

import argparse
import ast
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "third_party/adaptiveflow"
MANIFEST = BASE / "manifest.json"
PINS = {
    "LP": "b201c28d48fbaec75b6610fe403cfabeaaf6495d",
    "VS": "e1f09e04a1f3026655f38e36bd1edf423b0d61d6",
}
AUDIT = ROOT / "docs/adaptiveflow-inventory.json"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def retained():
    return {
        f.relative_to(BASE).as_posix(): sha(f.read_bytes())
        for f in sorted(BASE.rglob("*"))
        if f.is_file() and f != MANIFEST and "__pycache__" not in f.parts
    }


def protocols():
    tree = ast.parse((BASE / "VS/tools/templates/afvs_run.py").read_text())
    mapping = next(
        n.value
        for n in tree.body
        if isinstance(n, ast.Assign)
        and any(isinstance(k, ast.Name) and k.id == "DOCKING_PROGRAMS" for k in n.targets)
    )
    return {
        name.value: {
            "handlers": {key.value: ast.unparse(val) for key, val in zip(node.keys, node.values)},
            "status": "enabled via afvs"
            if name.value == "vina"
            else "disabled, external executable and rights unverified",
        }
        for name, node in zip(mapping.keys, mapping.values)
    }


def audit():
    files = {}
    sources = {}
    for key, rev in PINS.items():
        src = ROOT / ".local" / ("upstream-" + key)

        def git(*args):
            return subprocess.check_output(["git", "-C", str(src), *args])

        url = f"https://github.com/QuantumAI4Bio/AdaptiveFlow-{key}.git"
        if (
            git("remote", "get-url", "origin").decode().strip() != url
            or git("rev-parse", "v1.0.0^{commit}").decode().strip() != rev
        ):
            raise ValueError("Unexpected upstream remote or tag.")
        sources[key] = dict(remote=url, revision=rev, tag="v1.0.0")
        for entry in git("ls-tree", "-rz", rev).split(b"\0"):
            if not entry:
                continue
            header, path = entry.decode().split("\t", 1)
            mode, kind, blob = header.split()
            if kind != "blob":
                raise ValueError("Review nested dependency.")
            data = git("cat-file", "blob", blob)
            name = f"{key}/{path}"
            keep = (
                path == "LICENSE"
                or path.startswith("README")
                or (
                    path.startswith("tools/")
                    and not path.startswith("tools/bin/")
                    and not path.endswith("todo.all")
                )
            )
            entry_info = dict(blob=blob, bytes=len(data), mode=mode, retained=keep)
            if keep:
                if b"\x00" in data or (BASE / name).read_bytes() != data:
                    raise ValueError("Unexpected binary or local change in " + name)
                files[name] = sha(data)
            if b"\x00" not in data:
                lines = data.decode(errors="replace").splitlines()
                entry_info.update(
                    lines=len(lines),
                    licenseLines=[
                        i
                        for i, l in enumerate(lines[:60], 1)
                        if "license" in l.lower() or "copyright" in l.lower()
                    ],
                )
            sources[key].setdefault("tree", {})[path] = entry_info
    files["COPYING.v3"] = sha((BASE / "COPYING.v3").read_bytes())
    if files != retained():
        raise ValueError("Unexpected vendor files.")
    return dict(pins=PINS, sha256=files, protocols=protocols()), sources


def verify():
    m = json.loads(MANIFEST.read_text())
    if m["pins"] != PINS or retained() != m["sha256"] or protocols() != m["protocols"]:
        raise ValueError("AdaptiveFlow integrity check failed. Review the pinned sources and manifest.")
    print(
        f"Verified {len(m['sha256'])} AdaptiveFlow files and {len(m['protocols'])} upstream registrations."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", action="store_true")
    flags = parser.parse_args()
    if flags.audit:
        m, inventory = audit()
        for path, data in ((MANIFEST, m), (AUDIT, inventory)):
            path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    verify()
