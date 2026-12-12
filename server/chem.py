"""Bounded structure IO. All geometry uses the original receptor frame in Å."""

import json
import os
import subprocess
from pathlib import Path

import numpy as np
from Bio.SeqUtils import seq1

from . import store

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "server/data"
WEBINA = ROOT / ".local/vendor/webina/src"
RADII = dict(C=1.7, O=1.52, N=1.55, S=1.8, P=1.8, F=1.47, CL=1.75, BR=1.85, I=1.98, B=1.92, H=1.2)


def run(args, cwd=None, data=None, timeout=40):
    env = {
        k: os.environ[k]
        for k in ("PATH", "HOME", "TMPDIR", "LD_LIBRARY_PATH", "CUDA_VISIBLE_DEVICES")
        if k in os.environ
    }
    env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", NODE_NO_WARNINGS="1")
    proc = subprocess.run(
        args, input=data, text=True, capture_output=True, timeout=timeout, cwd=cwd, env=env
    )
    if proc.returncode:
        raise ValueError(
            f"{Path(args[0]).name} failed ({proc.returncode}). " + (proc.stderr or proc.stdout)[-360:]
        )
    return proc.stdout, proc.stderr


def coord(line):
    return [float(line[i : i + 8]) for i in (30, 38, 46)]


def finite(xyz):
    if not np.isfinite(xyz).all() or np.max(np.abs(xyz)) > 5000:
        raise ValueError("Invalid molecular coordinates.")


def residue(line):
    return f"{line[21].strip() or '_'}:{line[17:20].strip()}{line[22:27].strip()}"


def protein(text):
    lines = [
        l
        for l in text.split("ENDMDL")[0].splitlines()
        if l.startswith("ATOM  ") and len(l) >= 54 and l[16] in " A"
    ]
    if not 10 <= len(lines) <= 40000 or not any(l[12:16].strip() == "CA" for l in lines):
        raise ValueError("Expected a protein PDB file with 10–40,000 atoms and alpha carbons.")
    for line in lines:
        int(line[22:26])
        if not line[12:16].strip() or not line[17:20].strip().isalnum():
            raise ValueError("Invalid PDB atom record.")
    finite(np.array([coord(l) for l in lines]))
    return lines


def heavy(lines):
    return [l for l in lines if element(l) not in ("H", "D")]


def element(l):
    return l[76:78].strip().upper() or l[12:16].strip().lstrip("0123456789")[:1].upper()


def sdf(text):
    lines = text.splitlines()
    if len(lines) < 7 or "V2000" not in lines[3] or text.count("M  END") != 1:
        raise ValueError("Supply a single V2000 SDF or MOL record.")
    n, b = int(lines[3][:3]), int(lines[3][3:6])
    if not 2 <= n <= 128 or not 1 <= b <= 192 or len(lines) < 5 + n + b:
        raise ValueError("Expected 2–128 atoms and 1–192 bonds.")
    xyz = np.array([[float(l[i : i + 10]) for i in (0, 10, 20)] for l in lines[4 : 4 + n]])
    finite(xyz)
    symbols = [l[31:34].strip().upper() for l in lines[4 : 4 + n]]
    if any(s not in RADII for s in symbols) or symbols.count("H") > n - 2:
        raise ValueError("Unsupported elements or fewer than two heavy atoms.")
    bonds = []
    for line in lines[4 + n : 4 + n + b]:
        a, c = int(line[:3]) - 1, int(line[3:6]) - 1
        if not 0 <= a < n or not 0 <= c < n or a == c or int(line[6:9]) not in range(1, 5):
            raise ValueError("Invalid SDF bond.")
        bonds.append((a, c))
    mask = np.array([s != "H" for s in symbols])
    indices = np.cumsum(mask) - 1
    return (
        xyz[mask],
        [s for s in symbols if s != "H"],
        [(int(indices[i]), int(indices[j])) for i, j in bonds if mask[i] and mask[j]],
    )


def pose_sdf(text, xyz):
    """Write heavy atoms with original bond orders, excluding stale hydrogen positions."""
    lines = text.splitlines()
    n, b = int(lines[3][:3]), int(lines[3][3:6])
    ids = {}
    atoms = []
    for i, l in enumerate(lines[4 : 4 + n], 1):
        if l[31:34].strip().upper() == "H":
            continue
        p = xyz[len(atoms)]
        atoms.append("".join(f"{v:10.4f}" for v in p) + l[30:])
        ids[i] = len(atoms)
    bonds = []
    for l in lines[4 + n : 4 + n + b]:
        i, j = int(l[:3]), int(l[3:6])
        if i in ids and j in ids:
            bonds.append(f"{ids[i]:3}{ids[j]:3}" + l[6:])
    props = []
    for l in lines[4 + n + b :]:
        if l.startswith(("M  CHG", "M  ISO", "M  RAD")):
            v = list(map(int, l.split()[3:]))
            for a, c in zip(v[::2], v[1::2]):
                if a in ids:
                    props.append(f"{l[:6]}  1{ids[a]:4}{c:4}")
    return "\n".join(
        [
            lines[0],
            "  Quantein          3D",
            "",
            f"{len(atoms):3}{len(bonds):3}" + lines[3][6:],
            *atoms,
            *bonds,
            *props,
            "M  END",
            "$$$$",
            "",
        ]
    )


def properties(text):
    xyz, _, _ = sdf(text)
    out, _ = run(["node", ROOT / "scripts/descriptors.cjs"], data=text, timeout=12)
    props = json.loads(out)
    if "." in props["smiles"]:
        raise ValueError("Separate salts and disconnected fragments before docking.")
    props["atoms"] = len(xyz)
    props["ready"] = bool("3D" in text.splitlines()[1] or np.ptp(xyz[:, 2]) > 0.001)
    return props


def reference():
    lines = (DATA / "181L.pdb").read_text().splitlines()
    return np.array([coord(l) for l in lines if l.startswith("HETATM") and l[17:20] == "BNZ"])


def add_asset(owner, p, name, kind, text, source, **meta):
    if len(p["assets"]) >= 48 or len(text.encode()) > 5_000_000 or "\0" in text:
        raise ValueError("Limit of 48 files per project and 5 MB per file.")
    if kind == "protein":
        atoms = protein(text)
        seq = {}
        for l in atoms:
            if l[12:16].strip() == "CA":
                k = l[21].strip() or "_"
                seq[k] = seq.get(k, "") + seq1(l[17:20])
        meta.update(atoms=len(atoms), sequence=seq, residues=sum(map(len, seq.values())))
    elif kind == "ligand":
        meta.update(properties(text))
        if any(a.get("smiles") == meta["smiles"] for a in p["assets"]):
            raise ValueError("This molecule is already in the project (canonical SMILES match).")
    sha = store.put(owner, p["id"], text.encode())
    obj = dict(
        id=store.uid(), name=name[:96], kind=kind, source=source, sha=sha, created=store.now(), **meta
    )
    p["assets"].append(obj)
    return obj


def new_project(owner, name, sample=False):
    p = dict(
        id=store.uid(), state="idle", name=name, rev=0, assets=[], jobs=[], history=[], sample=sample
    )
    if sample:
        src = "https://files.rcsb.org/download/181L.pdb"
        add_asset(
            owner,
            p,
            "T4 lysozyme",
            "protein",
            (DATA / "181L.pdb").read_text(),
            src,
            code="181L",
            method="X-ray diffraction",
            resolution=1.8,
            ref=True,
        )
        for name in ["benzene", "toluene"]:
            add_asset(
                owner,
                p,
                name.title(),
                "ligand",
                (DATA / f"{name}.sdf").read_text(),
                "Idealized 3D ring geometry, 1.397 Å sides. Independent of crystal pose.",
                ref=name == "benzene",
            )
        add_asset(
            owner,
            p,
            "BNZ · crystal pose",
            "reference",
            pose_sdf((DATA / "benzene.sdf").read_text(), reference()),
            src,
        )
    return p


def distances(x, y):
    return np.sqrt(np.maximum(0, (x * x).sum(-1)[..., None] + (y * y).sum(-1) - 2 * (x @ y.T)))


def contacts(xyz, lines, cutoff=4.5):
    d = distances(xyz, np.array([coord(l) for l in lines])).min(0)
    result = {}
    for i in d.argsort():
        if d[i] > cutoff:
            break
        result.setdefault(residue(lines[i]), round(float(d[i]), 2))
    return result


def inspect_pose(lines, text, pose):
    original, symbols, bonds = sdf(text)
    finite(pose)
    if original.shape != pose.shape:
        raise ValueError("Mismatched heavy atoms.")
    rec = np.array([coord(l) for l in lines])
    d = distances(pose, rec)
    vdw = np.array([RADII[s] for s in symbols])[:, None] + np.array(
        [RADII.get(element(l), 1.7) for l in lines]
    )
    internal = distances(pose, pose)
    bad = 0
    for a, b in bonds:
        length = internal[a, b]
        bad += int(
            not 0.9 <= length <= 2.3 or abs(length - np.linalg.norm(original[a] - original[b])) > 0.18
        )
        internal[a, b] = internal[b, a] = np.inf
    return dict(
        clashes=int((d < 0.7 * vdw).sum()),
        bonds=bad,
        overlaps=int(np.triu(internal < 1.4, 1).sum()),
        contacts=contacts(pose, lines),
        nearest=round(float(d.min()), 3),
    )


def rmsd(x, y, benzene=False):
    # Receptor frame. Only the benzene benchmark has graph symmetry correction.
    matches = [y]
    if benzene:
        matches = [np.roll(z, i, axis=0) for z in (y, y[::-1]) for i in range(6)]
    return round(min(float(np.sqrt(((x - z) ** 2).sum() / len(x))) for z in matches), 4)


def pockets(lines):
    """Rank grid voids by enclosure in opposing directions, then suppress nearby maxima."""
    xyz = np.array([coord(l) for l in heavy(lines)])
    if len(xyz) > 6500:
        raise ValueError(
            "Automatic cavity search supports 6,500 atoms. Select residues for larger structures."
        )
    axes = [np.arange(a, b, 2.0) for a, b in zip(xyz.min(0), xyz.max(0))]
    if np.prod([len(a) for a in axes]) > 120_000:
        raise ValueError("Select a smaller region by residue.")
    grid = np.stack(np.meshgrid(*axes), -1).reshape(-1, 3)
    candidates = []
    for chunk in np.array_split(grid, max(1, len(grid) // 128)):
        d = distances(chunk, xyz)
        for v, row in zip(chunk, d):
            r = row.min()
            if not 3.2 <= r <= 5.8:
                continue
            near = row < 9
            vectors = (xyz[near] - v) / row[near, None]
            if len(vectors) < 12:
                continue
            cover = np.minimum(vectors.max(0), -vectors.min(0)).min()
            if cover > 0.52:
                candidates.append((cover * r * len(vectors) ** 0.33, v))
    hits = []
    for score, v in sorted(candidates, key=lambda t: -t[0]):
        if all(np.linalg.norm(v - other) > 7 for other in hits):
            hits.append(v)
        if len(hits) == 4:
            break
    return [dict(center=v.round(3).tolist(), contacts=contacts(v[None], heavy(lines), 6)) for v in hits]
