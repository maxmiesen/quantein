"""Validated local docking adapters. The process has no database credentials."""

import json
import os
import platform
import re
import resource
import shutil
import sys
import time
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from . import chem
from scientific import afvs, library


def cli(name):
    path = Path(sys.executable).parent / name
    return str(path) if path.is_file() else shutil.which(name)


Engine = Literal["afvs", "vina", "rigid", "gnina"]


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    protein: str
    ligands: list[str] = Field(min_length=1, max_length=8)
    engines: list[Engine] = Field(min_length=1, max_length=3)
    center: tuple[float, float, float]
    size: float = Field(12, ge=8, le=26)
    modes: int = Field(4, ge=1, le=9)
    seed: int = Field(41, ge=1, le=2147483646)
    effort: int = Field(2, ge=1, le=12)
    prep: Literal["babel", "meeko"] = "meeko"

    @model_validator(mode="after")
    def bounds(self):
        if (
            max(map(abs, self.center)) > 5000
            or len(set(self.ligands)) != len(self.ligands)
            or len(set(self.engines)) != len(self.engines)
        ):
            raise ValueError("Out-of-range center or repeated inputs.")
        if self.effort * len(self.ligands) * len(self.engines) > 96:
            raise ValueError("Reduce screening batch or effort to fit the CPU quota.")
        return self


def registry():
    wasm = (chem.WEBINA / "Webina/vina.wasm").exists() and bool(shutil.which("node"))
    gnina = bool(
        shutil.which("gnina")
        and os.getenv("GNINA_APPROVED") == "1"
        and os.getenv("GNINA_VERSION")
        and os.getenv("GNINA_MODEL")
    )

    def tool(
        name,
        version,
        license,
        operation,
        inputs,
        outputs,
        execution,
        limits,
        available=True,
        hardware="1 CPU",
    ):
        return dict(
            name=name,
            version=version,
            license=license,
            operation=operation,
            inputs=inputs,
            outputs=outputs,
            hardware=hardware,
            execution=execution,
            limitations=limits,
            available=available,
            benchmarks="See measured jobs. No accuracy prior.",
        )

    def dock(name, version, license, exe, limits, enabled, unit):
        return dict(
            **tool(
                name,
                version,
                license,
                "dock",
                "Plan + protein PDB + ligand SDF",
                "Pose SDF, score, checks, raw output",
                exe,
                limits,
                enabled,
            ),
            unit=unit,
        )

    af_ready = wasm and os.access(afvs.BIN / "vina", os.X_OK) and library.SELECTOR.is_file()
    return {
        "afvs": {
            **dock(
                "AdaptiveFlow · Vina",
                "AFVS 1.0.0 · Vina 1.2.3 · Webina 1.0.5",
                "GPL-2.0-or-later runner / Apache-2.0 engine",
                "AFVS docking_process_batch → local Vina WASM",
                "Rigid receptor. Same scoring engine as direct Vina. Agreement is a regression check only.",
                af_ready,
                "kcal/mol",
            ),
            "upstream": afvs.PIN,
            "cost": "One CPU per run, 300 s ceiling including validation",
            "benchmarks": "Known-site top pose RMSD in Å (local, seed 41): 181L 0.915, 4W53 0.445, 3PTB 0.3953. See docs/redocking.json.",
        },
        "aflp": {
            **tool(
                "AdaptiveFlow LP",
                "1.0.0",
                "GPL-3.0-or-later runner",
                "prepare",
                "SMILES, MW/logP thresholds",
                "Tranche, raw PDB, 3D SDF",
                "Python / RDKit",
                "No protonation enumeration. Upstream ETKDG seed unset. Replay saved conformers.",
                af_ready,
            ),
            "upstream": library.LP_PIN,
            "cost": "4 conformers per selected candidate",
        },
        **{
            mode: {
                **tool(
                    "ATG · " + stat + " score",
                    "1.0.0",
                    "GPL-2.0 repository terms",
                    "screen",
                    "Pilot AFVS scores, held collections, budget",
                    "Selected collections, activity evidence",
                    "Local AFVS ATG selector",
                    "Only pilot-observed tranches. Sampling can miss good candidates.",
                    af_ready,
                ),
                "upstream": afvs.PIN,
                "cost": "Up to 10,000 rows and 24 AFVS dockings",
            }
            for mode, stat in zip(library.MODES, ("minimum", "mean"))
        },
        "vina": dock(
            "Direct Vina · regression control",
            "1.2.3 · Webina 1.0.5",
            "Apache-2.0",
            "Local WebAssembly",
            "Rigid receptor. Scores depend on protonation and search effort.",
            wasm,
            "kcal/mol",
        ),
        "rigid": dock(
            "Rigid search",
            "1.0",
            "Quantein source",
            "NumPy",
            "Experimental shape baseline. No torsions, charge, solvation or affinity calibration.",
            True,
            "shape units",
        ),
        "gnina": dock(
            "GNINA",
            os.getenv("GNINA_VERSION", "Unverified"),
            "Apache-2.0 / GPL dependencies, weights require review",
            "Local CLI",
            "Operator-approved built-in CNN only. CNNscore is model-specific.",
            gnina,
            "CNNscore",
        ),
        "babel": tool(
            "Open Babel",
            "Webina 4230729",
            "GPL-2.0",
            "prepare",
            "PDB, SDF",
            "PDBQT",
            "WebAssembly",
            "pH 7.4 heuristic. Compiled residue defaults. Inspect protonation.",
            wasm,
        ),
        "meeko": tool(
            "Meeko",
            "0.8.0",
            "LGPL-2.1",
            "prepare",
            "PDB, 3D SDF",
            "PDBQT",
            "CLI",
            "Standard amino acids only. RDKit adds ligand H with supplied ionization state.",
            bool(cli("mk_prepare_receptor.py") and cli("mk_prepare_ligand.py")),
        ),
        "rdkit": tool(
            "RDKit",
            "2026.09.3",
            "BSD-3-Clause",
            "validate",
            "V2000",
            "SMILES, descriptors",
            "MinimalLib WASM",
            "Requires a single connected ligand.",
        ),
        "bio": tool(
            "Biopython",
            "1.86",
            "Biopython License",
            "sequence",
            "PDB",
            "Observed one-letter sequence",
            "seq1",
            "Missing residues excluded.",
        ),
        "grid": tool(
            "Cavity grid",
            "1.0",
            "Quantein source",
            "regions",
            "PDB",
            "Centers and neighbors",
            "NumPy",
            "2 Å grid, geometric enclosure only.",
        ),
        "posebusters": tool(
            "PoseBusters",
            "0.6.5",
            "MIT",
            "inspect",
            "PDB + pose",
            "Per-test flags",
            "Python dock profile",
            "Checks plausibility, not experimental binding.",
        ),
        "checks": tool(
            "Pose checks",
            "1.0",
            "Quantein source",
            "inspect",
            "PDB + pose",
            "Distances and flags",
            "NumPy",
            "Heavy atoms only. No stereochemical or energy validation.",
        ),
        **{
            k: tool(
                n,
                v,
                lic,
                "lookup",
                "Public query or accession",
                out,
                "HTTPS",
                "External query requires explicit authorization. Source coverage varies.",
                True,
                "Network",
            )
            for k, n, v, lic, out in [
                ("rcsb", "RCSB PDB", "Search v2 / core v1", "CC0 archive", "PDB + metadata"),
                ("uniprot", "UniProt", "REST", "CC BY 4.0", "Sequence, PDB links"),
                ("pubchem", "PubChem", "PUG REST", "Source-specific", "SDF + properties"),
                ("chembl", "ChEMBL", "REST", "CC BY-SA 3.0", "SDF + assay records"),
            ]
        },
    }


def prepare(d, lines, ligand, plan):
    rec = "\n".join(lines) + "\n"
    (d / "protein.pdb").write_text(rec)
    (d / "ligand.sdf").write_text(ligand)
    logs = []
    if plan.prep == "babel":
        for k, data, file in [("protein", rec, "receptor.pdbqt"), ("ligand", ligand, "ligand.pdbqt")]:
            output, log = chem.run(["node", chem.ROOT / "scripts/convert.cjs", k], d, data)
            if "ATOM  " not in output:
                raise ValueError("Open Babel produced no atoms.")
            (d / file).write_text(output)
            logs.append(log)
    else:
        from Bio.Data.IUPACData import protein_letters_3to1
        from rdkit import Chem

        if any(line[17:20].title() not in protein_letters_3to1 for line in lines):
            raise ValueError("Use a standard amino acid receptor for Meeko.")
        mol = Chem.MolFromMolBlock(ligand, removeHs=False)
        if mol is None:
            raise ValueError("Cannot hydrogenate the ligand.")
        Chem.MolToMolFile(Chem.AddHs(mol, addCoords=True), str(d / "ligand-H.sdf"))
        for args in [
            [cli("mk_prepare_receptor.py"), "--read_pdb", "protein.pdb", "-p", "receptor.pdbqt"],
            [cli("mk_prepare_ligand.py"), "-i", "ligand-H.sdf", "-o", "ligand.pdbqt"],
        ]:
            logs.extend(chem.run(args, d))
    (d / "preparation.log").write_text("\n".join(logs))


def pdbqt(txt):
    return {
        int(l[6:11]): chem.coord(l)
        for l in txt.splitlines()
        if l.startswith(("ATOM  ", "HETATM")) and l.split()[-1] not in ("H", "HD", "HS")
    }


def external(engine, d, lines, text, plan):
    prepare(d, lines, text, plan)
    initial = chem.sdf(text)[0]
    atoms = pdbqt((d / "ligand.pdbqt").read_text())
    if len(atoms) != len(initial):
        raise ValueError("Heavy atom count changed during preparation.")
    delta = chem.distances(initial, np.array(list(atoms.values())))
    order = [list(atoms)[i] for i in delta.argmin(axis=1)]
    if len(set(order)) != len(initial) or delta.min(axis=1).max() > 0.02:
        raise ValueError("Cannot safely map the prepared atoms back to the input.")
    upstream_score = None
    if engine == "afvs":
        upstream_score = afvs.dock(d, plan)
    else:
        if engine == "vina":
            args = ["node", chem.ROOT / "scripts/vina.mjs"]
        else:
            args = [
                "gnina",
                "--receptor",
                "receptor.pdbqt",
                "--ligand",
                "ligand.sdf",
                "--out",
                "poses.sdf",
                "--cnn_scoring",
                "rescore",
                "--cnn",
                os.environ["GNINA_MODEL"],
                "--cpu",
                "1",
                "--no_gpu",
            ]
        for axis, v in zip("xyz", plan.center):
            args.extend(["--center_" + axis, str(v), "--size_" + axis, str(plan.size)])
        args.extend(
            [
                "--num_modes",
                str(plan.modes),
                "--exhaustiveness",
                str(plan.effort),
                "--seed",
                str(plan.seed),
            ]
        )
        stdout, stderr = chem.run(args, d, timeout=240)
        (d / "engine.log").write_text(stdout + "\n" + stderr)
    result = []
    if engine == "gnina":
        from rdkit import Chem

        template = Chem.MolFromMolBlock(text)
        if template is None:
            raise ValueError("Could not obtain an atom-mapping template.")
        for mol in Chem.SDMolSupplier(str(d / "poses.sdf")):
            if mol is None or not mol.HasProp("CNNscore"):
                raise ValueError("No parseable GNINA CNNscore.")
            match = mol.GetSubstructMatch(template, useChirality=True)
            if len(match) != len(initial) or mol.GetNumAtoms() != len(match):
                raise ValueError("Cannot verify GNINA ligand identity and atom mapping.")
            result.append(
                (float(mol.GetProp("CNNscore")), mol.GetConformer().GetPositions()[list(match)])
            )
        return result
    for model in (d / "poses.pdbqt").read_text().split("ENDMDL"):
        if "ATOM" not in model:
            continue
        pattern = r"VINA RESULT:\s*([-+.\deE]+)"
        match = re.search(pattern, model, re.I)
        if not match:
            raise ValueError("Missing model-specific score. Check the output format.")
        coords = pdbqt(model)
        if set(coords) != set(order):
            raise ValueError("Pose atom identifiers changed.")
        result.append((float(match[1]), np.array([coords[k] for k in order])))
    if upstream_score is not None and (not result or abs(result[0][0] - upstream_score) > 0.005):
        raise ValueError("AFVS first-mode score disagrees with Vina PDBQT.")
    return result


def rigid(d, lines, text, plan):
    """Independent multistart rigid docking with a dimensionless soft contact potential."""
    rng = np.random.default_rng(plan.seed)
    mol, symbols, _ = chem.sdf(text)
    mol = mol - mol.mean(0)
    origin = np.array(plan.center)
    near = [l for l in lines if np.max(abs(np.array(chem.coord(l)) - origin)) < plan.size / 2 + 7]
    if not near or len(near) * len(mol) > 190000:
        raise ValueError("Choose a box near a smaller site.")
    rec = np.array([chem.coord(l) for l in near])
    radii = np.array([chem.RADII[s] for s in symbols])[:, None] + np.array(
        [chem.RADII.get(chem.element(l), 1.7) for l in near]
    )

    def evaluate(x):
        gap = chem.distances(x, rec) - radii
        penalty = 6 * np.minimum(gap, 0) ** 2
        scores = (penalty - np.exp(-(((gap - 0.35) / 0.75) ** 2))).sum((1, 2))
        scores[np.abs(x - origin).max((1, 2)) > plan.size / 2] = np.inf
        return scores

    def rotate(batch, scale):
        axis = rng.normal(size=(len(batch), 1, 3))
        axis /= np.linalg.norm(axis, axis=2, keepdims=True)
        a = rng.uniform(-scale, scale, (len(batch), 1, 1))
        return (
            batch * np.cos(a)
            + np.cross(axis, batch) * np.sin(a)
            + axis * (axis * batch).sum(2, keepdims=True) * (1 - np.cos(a))
        )

    pool = []
    for _ in range(4 * plan.effort):
        x = rotate(np.broadcast_to(mol, (24, *mol.shape)), np.pi) + origin
        x[:12] += rng.uniform(-plan.size / 2, plan.size / 2, (12, 1, 3))
        x[12:] += rng.normal(size=(12, 1, 3)) * 1.25
        pool.extend(zip(evaluate(x), x))
    best = sorted(pool, key=lambda t: t[0])[:12]
    x = np.stack([t[1] for t in best])
    s = evaluate(x)
    for scale in np.geomspace(1, 0.025, 24 + plan.effort * 6):
        c = x.mean(1, keepdims=True)
        trial = c + rotate(x - c, scale) + rng.normal(size=c.shape) * scale
        values = evaluate(trial)
        x[values < s] = trial[values < s]
        s = np.minimum(s, values)
    poses = []
    for idx in np.argsort(s):
        if np.isfinite(s[idx]) and all(chem.rmsd(x[idx], y) > 0.75 for _, y in poses):
            poses.append((round(float(s[idx]), 5), x[idx]))
        if len(poses) >= plan.modes:
            break
    (d / "search.json").write_text(json.dumps([dict(score=v, xyz=y.tolist()) for v, y in poses]))
    return poses


def compute(engine, plan, d, protein, ligand, benchmark):
    start = time.monotonic()
    lines = chem.protein(protein)
    rec = chem.heavy(lines)
    predictions = (
        rigid(d, rec, ligand, plan) if engine == "rigid" else external(engine, d, lines, ligand, plan)
    )
    if not predictions:
        raise ValueError("No valid poses were returned.")
    poses = []
    raw = [f for f in d.iterdir() if f.is_file()]
    for i, (score, x) in enumerate(predictions):
        if not np.isfinite(score):
            raise ValueError("Invalid score.")
        checks = chem.inspect_pose(rec, ligand, x)
        path = f"pose-{i + 1}.sdf"
        (d / path).write_text(chem.pose_sdf(ligand, x))
        poses.append(
            dict(
                score=score,
                path=path,
                **checks,
                rmsd=chem.rmsd(x, chem.reference(), True) if benchmark else None,
            )
        )
    engine_seconds = round(time.monotonic() - start, 4)
    import pandas as pd
    from posebusters import PoseBusters

    rec_path = d / "protein.pdb"
    if not rec_path.exists():
        rec_path.write_text("\n".join(lines) + "\n")
        raw.append(rec_path)
    validator = PoseBusters(config="dock", max_workers=0)
    table = validator.bust([d / p["path"] for p in poses], mol_cond=rec_path)
    if len(table) != len(poses):
        raise ValueError("PoseBusters did not return one check per pose.")
    for p, (idx, row) in zip(poses, table.iterrows()):
        if Path(str(idx[0])).name != p["path"]:
            raise ValueError("PoseBusters output order mismatch.")
        p["validation"] = {key: None if pd.isna(v) else bool(v) for key, v in row.items()}
    (d / "posebusters.json").write_text(json.dumps({p["path"]: p["validation"] for p in poses}))
    raw.append(d / "posebusters.json")
    return dict(
        engineSeconds=engine_seconds,
        poses=poses,
        raw=[f.name for f in raw],
        seconds=round(time.monotonic() - start, 4),
    )


def environment():
    import importlib.metadata

    versions = {
        key: importlib.metadata.version(key)
        for key in [
            "rdkit",
            "meeko",
            "biopython",
            "posebusters",
            "scipy",
            "gemmi",
            "pandas",
            "pyarrow",
            "boto3",
            "ipython",
            "selfies",
            "func-timeout",
        ]
    }
    return dict(
        dependencies=versions,
        python=platform.python_version(),
        numpy=np.__version__,
        machine=platform.machine(),
        os=platform.system() + " " + platform.release(),
        logicalCPUs=os.cpu_count(),
        engineCPUs=1,
        node=chem.run(["node", "-v"])[0].strip(),
        gnina_model=os.getenv("GNINA_MODEL"),
    )


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    params = json.loads((folder / "request.json").read_text())
    if (
        params["engine"] not in ("afvs", "vina", "gnina", "rigid")
        or not registry()[params["engine"]]["available"]
    ):
        raise ValueError("Requested engine is not enabled on this worker.")
    work = folder / "outputs"
    work.mkdir()
    ligand = (
        library.conformer(params["candidate"], work)
        if "candidate" in params
        else (folder / "input.sdf").read_text()
    )
    result = compute(
        params["engine"],
        Plan(**params["plan"]),
        work,
        (folder / "input.pdb").read_text(),
        ligand,
        params["benchmark"],
    )
    stats = [resource.getrusage(x) for x in [resource.RUSAGE_SELF, resource.RUSAGE_CHILDREN]]
    result["peakMiB"] = round(
        max(s.ru_maxrss for s in stats) / (1024 ** (2 if sys.platform == "darwin" else 1)), 1
    )
    result["cpuSeconds"] = round(sum(s.ru_utime + s.ru_stime for s in stats), 4)
    (folder / "result.json").write_text(json.dumps(result, allow_nan=False))
