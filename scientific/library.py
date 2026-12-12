"""File-driven AFLP ligand preparation and AFVS adaptive tranche selection."""

import json
import random
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

LP_PIN = "b201c28d48fbaec75b6610fe403cfabeaaf6495d"
SELECTOR = (
    Path(__file__).resolve().parents[1]
    / "third_party/adaptiveflow/VS/tools/templates"
    / "create_todofile_atg-primaryscreen.py"
)
PARTITIONS = {"mw_file": [200, 300, 400, 450], "logp_file": [0, 2, 3, 4, 5]}
MODES = ("tranche_min_score", "tranche_ave_score")


def records(text):
    if len(text.encode()) > 1_000_000 or not text.isascii():
        raise ValueError("Use an ASCII SMILES file up to 1 MB.")
    rows = []
    for i, line in enumerate(text.splitlines(), 1):
        fields = line.split()
        if not fields:
            continue
        if (
            len(fields) > 2
            or not re.fullmatch(r"[a-zA-Z0-9@#%+\[\]()=/\\-]{1,300}", fields[0])
            or (len(fields) == 2 and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,47}", fields[1]))
        ):
            raise ValueError(f"Expected SMILES and an optional single ID at line {i}.")
        rows.append(
            dict(id=str(i), smiles=fields[0], name=fields[1] if len(fields) == 2 else f"Row-{i}")
        )
    if not 2 <= len(rows) <= 10000 or len(set(r["name"] for r in rows)) != len(rows):
        raise ValueError("Supply 2–10,000 rows with unique candidate IDs.")
    return rows


def classify(text, settings):
    from rdkit import Chem
    from rdkit.Chem import Descriptors
    from third_party.adaptiveflow.LP.tools import aflp_run

    ctx = dict(config=dict(tranche_types=list(PARTITIONS), tranche_partitions=PARTITIONS))
    seen = set()
    groups = defaultdict(list)
    counts = dict(invalid=0, duplicate=0, filtered=0)
    for row in records(text):
        mol = Chem.MolFromSmiles(row["smiles"])
        if (
            mol is None
            or not 2 <= mol.GetNumHeavyAtoms() <= 80
            or any(
                a.GetSymbol() not in {"C", "N", "O", "S", "F", "Cl", "Br", "I", "P", "B"}
                or a.GetIsotope()
                or a.GetNumRadicalElectrons()
                or a.GetAtomMapNum()
                for a in mol.GetAtoms()
            )
        ):
            counts["invalid"] += 1
            continue
        key = Chem.MolToSmiles(mol)
        if key in seen:
            counts["duplicate"] += 1
            continue
        seen.add(key)
        mw, logp = Descriptors.MolWt(mol), Descriptors.MolLogP(mol)
        if mw > settings["maxMW"] or logp > settings["maxLogP"]:
            counts["filtered"] += 1
            continue
        tautomer = {"attr": {"mw_file": mw, "logp_file": logp}, "remarks": {}}
        aflp_run.tranche_assignment(ctx, {}, tautomer)
        row.update(smiles=key, mw=mw, logp=logp, tranche=tautomer["tranche_string"])
        groups[row["tranche"]].append(row)
    # Representative sampling is Quantein policy. ATG makes the primary selection.
    rng = random.Random(settings["seed"])
    for pool in groups.values():
        rng.shuffle(pool)
    order = sorted(groups, key=lambda k: (-len(groups[k]), k))
    sample = []
    while len(sample) < settings["pilot"]:
        remaining = [k for k in order if groups[k]]
        if not remaining:
            break
        for k in remaining:
            sample.append(groups[k].pop())
            if len(sample) == settings["pilot"]:
                break
    held = [row for k in order for row in groups[k]]
    return dict(
        sample=sample,
        held=held,
        counts={**counts, "eligible": len(sample) + len(held), "tranches": len(groups)},
        partitions=PARTITIONS,
        upstream=LP_PIN,
    )


def conformer(row, d):
    from rdkit import Chem
    from third_party.adaptiveflow.LP.tools import aflp_run

    target = d / "aflp.pdb"
    aflp_run.rdkit_generate_conformation(
        {"config": {"rdkit_conformation_num": 4}},
        {"smi_protomer": row["smiles"], "key": row["id"], "remarks": {"compound": row["id"]}},
        str(target),
    )
    Path(str(target) + ".tmp").unlink(missing_ok=True)
    mol = Chem.AddHs(Chem.MolFromSmiles(row["smiles"]))
    pdb = Chem.MolFromPDBFile(str(target), removeHs=False, sanitize=False, proximityBonding=False)
    if pdb is None or [a.GetSymbol() for a in pdb.GetAtoms()] != [a.GetSymbol() for a in mol.GetAtoms()]:
        raise ValueError("AFLP conformer atom sequence mismatch.")
    mol.AddConformer(pdb.GetConformer())
    mol = Chem.RemoveHs(mol)
    mol.SetProp("_Name", row["name"])
    return Chem.MolToMolBlock(mol) + "$$$$\n"


def select(held, scores, mode, count, d):
    import pandas as pd

    if mode not in MODES or not 1 <= count <= 24:
        raise ValueError("Unsupported ATG selection.")
    observed = {s["Tranche"] for s in scores}
    pool = {f"{r['tranche']}_{r['id']}": r for r in held if r["tranche"] in observed}
    count = min(count, len(pool))
    if count == 0:
        return []
    df = pd.DataFrame(
        [dict(Tranche=r["tranche"], Collection=r["id"], LigandCount=1) for r in pool.values()]
    )
    df.to_parquet(d / "collections.parquet", index=False)
    df.groupby("Tranche", as_index=False)["LigandCount"].sum().to_parquet(
        d / "tranches.parquet", index=False
    )
    pd.DataFrame(scores, columns=["Tranche", "Collection", "LigandAFID", "ScoreMin"]).to_csv(
        d / "prescreen.csv.gz", index=False, compression={"method": "gzip", "mtime": 0}
    )
    run = subprocess.run(
        [
            sys.executable,
            SELECTOR,
            "prescreen.csv.gz",
            "collections.parquet",
            "tranches.parquet",
            mode,
            "todo.txt",
            str(count),
            ".*",
        ],
        cwd=d,
        timeout=45,
        check=True,
        capture_output=True,
        text=True,
    )
    (d / "atg.log").write_text(run.stdout + "\n" + run.stderr)
    keys = []
    for line in (d / "todo.txt").read_text().splitlines():
        key, n = line.split()
        if n != "1" or key not in pool or key in keys:
            raise ValueError("ATG selected an invalid collection.")
        keys.append(key)
    if len(keys) != count:
        raise ValueError("ATG returned an unexpected selection count.")
    return [pool[key] for key in keys]


if __name__ == "__main__":
    root = Path(sys.argv[1])
    data = json.loads((root / "request.json").read_text())
    out = root / "outputs"
    out.mkdir()
    if data["action"] == "classify":
        result = classify((root / "input.smi").read_text(), data["settings"])
        (out / "tranches.json").write_text(json.dumps(result, allow_nan=False))
    elif data["action"] == "select":
        result = select(data["held"], data["scores"], data["mode"], data["count"], out)
    else:
        raise ValueError("Unknown library action.")
    (root / "result.json").write_text(json.dumps(result, allow_nan=False))
