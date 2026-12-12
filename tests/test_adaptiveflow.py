"""Paired known-site redocking. Run as a module to save measured results."""

import hashlib
import zipfile
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

import numpy as np
import pytest

from server import chem, engines

DATA = Path(__file__).resolve().parent / "data"
CASES = {
    "181L": (chem.DATA / "181L.pdb", chem.DATA / "benzene.sdf", (26.911, 6.126, 4.179), "BNZ"),
    "4W53": (DATA / "4W53.pdb", chem.DATA / "toluene.sdf", (-33.7, 6.2, 4.0), "MBN"),
    "3PTB": (DATA / "3PTB.pdb", DATA / "benzamidine.sdf", (-1.76, 14.46, 16.92), "BEN"),
}


def crystal_rmsd(code, xyz):
    if code == "181L":
        return chem.rmsd(xyz, chem.reference(), True)
    path, _, _, residue = CASES[code]
    atoms = {
        l[12:16].strip(): chem.coord(l)
        for l in path.read_text().splitlines()
        if l.startswith("HETATM") and l[17:20] == residue
    }
    # Only graph-equivalent atom permutations, in the fixed protein frame.
    ring = ["C" + str(i) for i in range(1, 7)]
    if code == "4W53":
        orders = [r + ["C"] for r in (ring, ring[:1] + ring[:0:-1])]
    else:
        orders = [
            r + ["C"] + ns
            for r in (ring[1:] + ring[:1], ring[::-1])
            for ns in (["N1", "N2"], ["N2", "N1"])
        ]
    return min(chem.rmsd(xyz, np.array([atoms[a] for a in keys])) for keys in orders)


def measure(code, protocol, dest):
    receptor, ligand, center, _ = CASES[code]
    plan = engines.Plan(
        protein=code,
        ligands=[ligand.stem],
        center=center,
        prep="babel" if code == "4W53" else "meeko",
        engines=[protocol],
    )
    dest.mkdir()
    start = time.monotonic()
    result = engines.compute(protocol, plan, dest, receptor.read_text(), ligand.read_text(), False)
    elapsed = time.monotonic() - start
    stats = [resource.getrusage(x) for x in [resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN]]
    measurements = dict(
        cpuSeconds=round(sum(s.ru_utime + s.ru_stime for s in stats), 3),
        peakMiB=round(
            max(s.ru_maxrss for s in stats) / (1024 ** (2 if sys.platform == "darwin" else 1)), 1
        ),
        seconds=round(elapsed, 3),
        engineSeconds=result["engineSeconds"],
    )
    top = result["poses"][0]
    xyz = chem.sdf((dest / top["path"]).read_text())[0]
    measurements.update(
        rmsd=crystal_rmsd(code, xyz),
        scores=[p["score"] for p in result["poses"]],
        allPoseRMSD=[
            crystal_rmsd(code, chem.sdf((dest / p["path"]).read_text())[0]) for p in result["poses"]
        ],
        topPoseGeometry={k: top[k] for k in ("bonds", "overlaps", "clashes", "nearest")},
        pdbqtSHA256=hashlib.sha256((dest / "poses.pdbqt").read_bytes()).hexdigest(),
        failedChecks=[k for k, v in top["validation"].items() if v is False],
        checks=sum(v is not None for v in top["validation"].values()),
        params=plan.model_dump(),
    )
    (dest / "metrics.json").write_text(json.dumps(measurements))


def paired(code, tmp):
    records = {}
    for key in ("vina", "afvs"):
        dest = tmp / key
        run = subprocess.run(
            [sys.executable, "-m", "tests.test_adaptiveflow", code, key, str(dest)],
            capture_output=True,
            text=True,
            timeout=300,
            env={**os.environ, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"},
        )
        if run.returncode:
            raise ValueError(run.stderr[-1800:])
        records[key] = json.loads((dest / "metrics.json").read_text())
    for filename in ["receptor.pdbqt", "ligand.pdbqt", "poses.pdbqt"]:
        assert (tmp / "vina" / filename).read_bytes() == (tmp / "afvs" / filename).read_bytes()
    top = records["afvs"]
    assert json.loads((tmp / "afvs" / "afvs.json").read_text())["status"] == "success"
    assert top["scores"] == records["vina"]["scores"]
    assert top["pdbqtSHA256"] == records["vina"]["pdbqtSHA256"]
    assert not top["failedChecks"]
    assert top["checks"] > 0 and top["failedChecks"] == records["vina"]["failedChecks"]
    assert top["rmsd"] == records["vina"]["rmsd"]
    assert 0 < top["rmsd"] < 2.0, top
    if code == "181L":
        assert top["scores"][0] == pytest.approx(-5.453, abs=0.01)
        assert top["rmsd"] == pytest.approx(0.915, abs=0.02)
    return records


@pytest.mark.parametrize("code", CASES)
def test_known_site(code, tmp_path):
    paired(code, tmp_path)


if __name__ == "__main__":
    if len(sys.argv) == 4:
        measure(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
    else:
        report = {"environment": engines.environment(), "redocking": {}}
        Path(".local").mkdir(exist_ok=True)
        with zipfile.ZipFile(".local/adaptiveflow-redocking.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for code in CASES:
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp)
                    report["redocking"][code] = paired(code, root)
                    for path in root.rglob("*"):
                        if path.is_file():
                            z.write(path, code + "/" + path.relative_to(root).as_posix())
                    for f in CASES[code][:2]:
                        z.write(f, code + "/inputs/" + f.name)
            Path("docs/redocking.json").write_text(json.dumps(report, indent=2) + "\n")
            z.write("docs/redocking.json", "redocking.json")
            z.write("tests/fixtures.json", "fixtures.json")
