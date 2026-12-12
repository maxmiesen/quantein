"""Explicit public lookups. Requests never contain project context or uploaded coordinates."""

import json
import re
from urllib.parse import quote

import requests

from . import chem

PUG = "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/"
EBI = "https://www.ebi.ac.uk/chembl/api/data/"
UNI = "https://rest.uniprot.org/uniprotkb/"
CORE = "https://data.rcsb.org/rest/v1/core/entry/"


def get(url, params=None, raw=False):
    try:
        with requests.get(
            url,
            params=params,
            timeout=(5, 15),
            stream=True,
            allow_redirects=False,
            headers={"User-Agent": "Quantein/1.0 research workspace"},
        ) as r:
            if r.status_code == 404:
                raise ValueError("No public record or conformer found.")
            if r.status_code != 200:
                raise ValueError(f"Source returned HTTP {r.status_code}. Try again later.")
            buf = bytearray()
            for chunk in r.iter_content(65536):
                buf.extend(chunk)
                if len(buf) > 5_000_000:
                    raise ValueError("Public record exceeds 5 MB.")
            return buf.decode() if raw else json.loads(buf)
    except requests.RequestException as e:
        raise ValueError("Public source unavailable. Check connectivity and retry.") from e


def search(db, q):
    if db == "rcsb":
        if re.fullmatch("[0-9][a-zA-Z0-9]{3}", q):
            row = get(CORE + q.upper())
            return [dict(id=q.upper(), name=row["struct"]["title"])]
        spec = dict(
            query=dict(type="terminal", service="full_text", parameters=dict(value=q)),
            return_type="entry",
            request_options=dict(results_content_type=["experimental"], paginate=dict(start=0, rows=8)),
        )
        rows = get("https://search.rcsb.org/rcsbsearch/v2/query", {"json": json.dumps(spec)})
        return [
            dict(id=r["identifier"], name="Experimental PDB structure")
            for r in rows.get("result_set", [])
        ]
    if db == "uniprot":
        return [
            dict(id=r["primaryAccession"], name=r.get("uniProtkbId", "Protein"))
            for r in get(UNI + "search", dict(query=q, format="json", size=8, fields="accession,id"))[
                "results"
            ]
        ]
    if db == "pubchem":
        kind = "cid" if q.isnumeric() else "name"
        rows = get(PUG + kind + "/" + quote(q, safe="") + "/property/Title,SMILES,MolecularFormula/JSON")
        return [
            dict(id=str(r["CID"]), name=r.get("Title") or r.get("MolecularFormula"))
            for r in rows["PropertyTable"]["Properties"][:8]
        ]
    rows = get(EBI + "molecule/search.json", dict(q=q, limit=8))
    return [
        dict(id=r["molecule_chembl_id"], name=r.get("pref_name") or "ChEMBL molecule")
        for r in rows["molecules"]
    ]


def retrieve(owner, p, db, code):
    code = code.upper()
    patterns = dict(
        rcsb=r"[0-9][A-Z0-9]{3}", chembl=r"CHEMBL\d+", pubchem=r"\d{1,12}", uniprot=r"[A-Z0-9]{6,10}"
    )
    if not re.fullmatch(patterns[db], code):
        raise ValueError("Invalid accession.")
    if db == "rcsb":
        url = f"https://files.rcsb.org/download/{code}.pdb"
        row = get(CORE + code)
        if not row.get("exptl"):
            raise ValueError("No experimental method provided.")
        return chem.add_asset(
            owner,
            p,
            row["struct"]["title"],
            "protein",
            get(url, raw=True),
            url,
            code=code,
            method=row["exptl"][0]["method"],
            resolution=(row.get("rcsb_entry_info", {}).get("resolution_combined") or [None])[0],
        )
    if db == "uniprot":
        url = UNI + code + ".json"
        r = get(url)
        pdb = [x["id"] for x in r.get("uniProtKBCrossReferences", []) if x["database"] == "PDB"]
        return chem.add_asset(
            owner, p, r["uniProtkbId"], "sequence", r["sequence"]["value"], url, code=code, pdb=pdb[:100]
        )
    if db == "pubchem":
        url = PUG + "cid/" + code + "/SDF?record_type=3d"
        name = (
            get(PUG + "cid/" + code + "/property/Title/JSON")["PropertyTable"]["Properties"][0].get(
                "Title"
            )
            or code
        )
        return chem.add_asset(owner, p, name, "ligand", get(url, raw=True), url, code=code)
    url = EBI + "molecule/" + code + ".sdf"
    fields = (
        "assay_chembl_id",
        "target_chembl_id",
        "standard_type",
        "standard_relation",
        "standard_value",
        "standard_units",
        "document_chembl_id",
    )
    rows = get(EBI + "activity.json", dict(molecule_chembl_id=code, limit=20))["activities"]
    activities = [{k: x.get(k) for k in fields} for x in rows]
    text = get(url, raw=True)
    meta = {
        "code": code,
        "activities": activities,
        "activity_source": EBI + "activity.json?molecule_chembl_id=" + code,
    }
    if not chem.properties(text)["ready"]:
        try:
            from rdkit import Chem
            from rdkit.Chem import AllChem

            m = Chem.AddHs(Chem.MolFromMolBlock(text))
            params = AllChem.ETKDGv3()
            params.randomSeed = 41
            if AllChem.EmbedMolecule(m, params) == 0:
                meta.update(
                    preparation="ETKDGv3 seed 41", original=chem.store.put(owner, p["id"], text.encode())
                )
                text = Chem.MolToMolBlock(m) + "$$$$\n"
        except ImportError:
            pass
    return chem.add_asset(owner, p, code, "ligand", text, url, **meta)
