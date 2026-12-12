import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from scientific import library
from scientific.client import Quantein
from scripts.verify_sources import verify
from server import agent, chem, jobs
from tests.test_workspace import client as client, plan, start
from tests.screening import submit_screen


def test_fork_and_fixture_integrity():
    verify()
    for path, digest in json.loads(Path("tests/fixtures.json").read_text()).items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest


def test_chemical_filters():
    text = "Cc1ccccc1 tol\nC1=CC=CC=C1C same\nC1 missing\nCCCCCCCCCCCC long\nOc1ccccc1 p"
    x = library.classify(text, dict(maxMW=100, maxLogP=5, pilot=1, seed=41))
    assert x["counts"] == dict(eligible=2, tranches=1, duplicate=1, invalid=1, filtered=1)
    assert {r["tranche"] for r in x["sample"] + x["held"]} == {"AB"}
    assert x == library.classify(text, dict(maxMW=100, maxLogP=5, pilot=1, seed=41))
    for invalid in ("CC a\nCC a", "CC ok\nCC ;rm", "CC ../../file\nCC a", "CC\n" * 10001):
        with pytest.raises(ValueError):
            library.records(invalid)


def test_approval_and_limits(client):
    base, p = start(client)
    catalog = client.get("/api/tools/adaptiveflow").json()
    assert set(catalog["supported"]) == {"afvs", "aflp", *library.MODES}
    assert len(catalog["registrations"]) == 58
    pid = p["id"]
    api = Quantein("http://testserver/api", client)
    assert agent.local("Choose the most appropriate docking protocol").engine == "afvs"
    assert agent.local("Show me the 20 most promising candidates").action == "rank"
    msg = dict(text="Screen 10,000 molecules against this protein", protein=plan(p)["protein"])
    a = client.post(base + "/agent", json=msg).json()
    assert not a["jobs"] and a["history"][-1]["requested"] == 10000
    with pytest.raises(ValueError):
        api.submit(pid, plan(p), approved=False)
    for screen in [dict(mode="command"), dict(budget=25), dict(pilot=7, budget=5), dict(compare=9), {}]:
        assert (
            client.post(
                base + "/jobs", json=dict(approved=True, plan=plan(p), screen=screen)
            ).status_code
            == 422
        )
    jid = api.submit(pid, {**plan(p), "engines": ["afvs"]}, approved=True)
    assert api.cancel(pid, jid)["state"] == "cancelled"
    assert api.status(pid, jid)["state"] == "cancelled"
    assert client.get(base + "/jobs/nothing/results").status_code == 404


def test_campaign_to_export(client):
    base, p = start(client)
    route, j = submit_screen(client, base, p, budget=4, compare=1, mode="tranche_ave_score", pilot=3)
    pid, jid = p["id"], j["id"]
    api = Quantein("http://testserver/api", client)
    assert api.status(pid, jid)["progress"] == 100
    assert api.results(pid, jid)["state"] == "complete"
    c = j["campaign"]
    assert len(c["pilot"]) == 3 and len(c["selected"]) == 1
    assert set(c["pilot"]).isdisjoint(c["selected"])
    assert {"tranches.json", "collections.parquet", "prescreen.csv.gz", "todo.txt", "atg.log"} <= set(
        c["artifacts"]
    )
    assert len(c["rankings"]) == 4 and len(j["comparisons"]) == 1
    assert j["comparisons"][0]["ligand"] == c["rankings"][0]["ligand"]
    assert c["rankings"] == jobs.rank(j["results"])
    sha = c["rankings"][0]["sha"]
    sdf = api.structure(pid, jid, sha)
    assert hashlib.sha256(sdf).hexdigest() == sha and len(chem.sdf(sdf.decode())[0]) >= 2
    assert client.get(route + "/poses/" + p["assets"][0]["sha"]).status_code == 404
    with zipfile.ZipFile(io.BytesIO(client.get(base + "/export").content)) as archive:
        m = json.loads(archive.read("manifest.json"))
        for key, ext in m["artifacts"].items():
            assert hashlib.sha256(archive.read(f"artifacts/{key}.{ext}")).hexdigest() == key
        assert c["artifacts"]["todo.txt"] in m["artifacts"]
        assert "ligand.sdf" in j["results"][0]["raw"]
        assert "aflp.pdb" in j["results"][0]["raw"]
        assert "afvs.json" in j["results"][0]["raw"]
        assert c["rankings"][0]["name"] in archive.read("report.txt").decode()
    client.cookies.clear()
    start(client)
    for endpoint in [route, route + "/results", route + "/poses/" + sha, base + "/files/" + sha]:
        assert client.get(endpoint).status_code == 404
