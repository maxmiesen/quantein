"""Collect local package declarations and validation fixture hashes, without network access."""

from importlib.metadata import distributions
from pathlib import Path
import hashlib
import json

root = Path(__file__).resolve().parents[1]


def metadata(d):
    m = d.metadata
    terms = m.get("License-Expression") or m.get("License", "").split("\n")[0]
    if not terms or terms in ("UNKNOWN", "Other"):
        terms = " / ".join(
            v.split(" :: ")[-1] for v in m.get_all("Classifier", []) if v.startswith("License ::")
        )
    return dict(
        version=d.version,
        declared=terms[:120] or "Review installed license file",
        notices=[
            str(f)
            for f in d.files or []
            if Path(f).name.upper().startswith(("LICENSE", "COPYING", "NOTICE"))
        ],
    )


if __name__ == "__main__":
    lock = json.loads((root / "web/package-lock.json").read_text())
    packages = dict(
        python={d.name: metadata(d) for d in distributions()},
        npm={
            k: {
                "version": v.get("version"),
                "declared": v.get("license", "Review upstream"),
                "dev": v.get("dev", False),
            }
            for k, v in lock["packages"].items()
            if k
        },
    )
    (root / "docs/package-inventory.json").write_text(
        json.dumps(packages, indent=2, sort_keys=True) + "\n"
    )
    paths = [p for base in ["server/data", "tests/data"] for p in (root / base).iterdir() if p.is_file()]
    fixtures = {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths
    }
    (root / "tests/fixtures.json").write_text(json.dumps(fixtures, indent=2, sort_keys=True) + "\n")
