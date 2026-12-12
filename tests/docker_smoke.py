"""Offline smoke test for the nonroot science image. No dev packages needed."""

import tempfile
from pathlib import Path

from scientific import library
from server import chem, engines


def smoke():
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        assert engines.registry()["afvs"]["available"]
        plan = engines.Plan(
            protein="181L", ligands=["benzene"], engines=["afvs"], center=(26.911, 6.126, 4.179)
        )
        result = engines.compute(
            "afvs",
            plan,
            work,
            (chem.DATA / "181L.pdb").read_text(),
            (chem.DATA / "benzene.sdf").read_text(),
            True,
        )
        top = result["poses"][0]
        assert 0 < top["rmsd"] < 2.0 and top["validation"]["sanitization"]
        pool = library.classify(
            "Oc1ccccc1 phenol\nc1ccccc1 benzene", dict(seed=41, maxMW=500, maxLogP=5, pilot=1)
        )
        hit = pool["sample"][0]
        assert hit["name"] == "benzene"
        scores = [
            dict(
                Tranche=hit["tranche"], Collection=hit["id"], LigandAFID=hit["id"], ScoreMin=top["score"]
            )
        ]
        chosen = library.select(pool["held"], scores, "tranche_min_score", 1, work)
        assert len(chosen) == 1 and chosen[0]["name"] == "phenol"
        assert len(chem.sdf(library.conformer(chosen[0], work))[0]) == 7
        print("Offline AdaptiveFlow smoke passed", top["rmsd"])


if __name__ == "__main__":
    smoke()
