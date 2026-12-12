"""End-to-end workspace contracts, using real molecules and engines."""

import hashlib
import io
import json
import time
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from server import agent, chem, jobs, store
from server.api import app

headers = {"X-Quantein": "1"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ALLOW_GUEST", "1")
    monkeypatch.setattr(store, "HOME", tmp_path)
    monkeypatch.setattr(store, "URL", "")
    monkeypatch.setattr(store, "BUCKET", None)
    monkeypatch.setattr(jobs, "BROKER", None)
    with TestClient(app, headers=headers) as c:
        yield c


def start(c):
    res = c.post("/api/session", json={})
    assert res.status_code == 200, res.text
    p = res.json()["project"]
    return "/api/projects/" + p["id"], p


def plan(p):
    return dict(
        protein=p["assets"][0]["id"],
        ligands=[p["assets"][1]["id"]],
        center=[26.911, 6.126, 4.179],
        engines=["vina", "rigid"],
        modes=4,
        seed=41,
        effort=2,
        prep="meeko",
    )


def test_experimental_geometry():
    lines = chem.protein((chem.DATA / "181L.pdb").read_text())
    assert len(lines) == 1289 and len(chem.reference()) == 6
    ref = chem.reference()
    assert chem.rmsd(ref, np.roll(ref[::-1], 1, axis=0), True) == 0
    assert chem.rmsd(ref, ref + [1, 0, 0], True) == 1
    hit = chem.pockets(lines)[0]
    assert np.linalg.norm(ref.mean(0) - hit["center"]) < 2
    assert "A:ALA99" in hit["contacts"]
    text = (chem.DATA / "benzene.sdf").read_text()
    xyz = chem.sdf(text)[0]
    bad = xyz + chem.coord(lines[0])
    bad[0] = bad[2]
    flags = chem.inspect_pose(lines, text, bad)
    assert all(flags[k] > 0 for k in ["clashes", "overlaps", "bonds"])


def test_access_and_files(client):
    url, p = start(client)
    first = p["assets"][0]
    assert first["sequence"]["A"].startswith("MNIF")
    assert client.get(url + "/files/" + first["sha"]).content == (chem.DATA / "181L.pdb").read_bytes()
    other = TestClient(app, headers=headers)
    assert other.get(url).status_code == 401
    start(other)
    assert other.get(url).status_code == 404
    assert other.get(url + "/files/" + first["sha"]).status_code == 404
    assert other.get(url + "/export").status_code == 404
    assert client.post("/api/session", json={}, headers={"x-quantein": "0"}).status_code == 403
    auth = {"username": "scientist", "password": "A-long-test-password"}
    assert (
        client.post("/api/session", json=dict(mode="register", **auth)).json()["user"]["username"]
        == "scientist"
    )
    client.post("/api/session", json={"mode": "logout"})
    assert client.get(url).status_code == 401
    assert client.post("/api/session", json=dict(mode="login", **auth)).status_code == 200
    assert client.get(url).status_code == 200


def test_import_validation_and_approval(client):
    url, p = start(client)
    new = client.post("/api/projects", json={"name": "Independent project"}).json()
    route = "/api/projects/" + new["id"] + "/upload"
    for file, kind in [("181L.pdb", "protein"), ("toluene.sdf", "ligand")]:
        data = dict(name=file, kind=kind, text=(chem.DATA / file).read_text())
        res = client.post(route, json=data)
        assert res.status_code == 200
    assert client.post(route, json=data).status_code == 422
    assert client.post(route, json=dict(data, text="no molecular data here")).status_code == 422
    assert client.post("/api/search", json={"db": "rcsb", "query": "181L"}).status_code == 422
    assert client.post(url + "/jobs", json={"plan": plan(p)}).status_code == 422
    for extra in [
        dict(engines=["shell"]),
        dict(shell="computer"),
        dict(size=1000),
        dict(engines=["vina", "vina"]),
        dict(ligands=["other"]),
        dict(protein="unknown"),
    ]:
        assert (
            client.post(url + "/jobs", json=dict(plan={**plan(p), **extra}, approved=True)).status_code
            == 422
        )
    assert not client.get(url).json()["jobs"]


def test_tools_and_cancellation(client):
    url, p = start(client)
    params = plan(p)
    msg = dict(
        text="Dock these molecules with both engines",
        protein=params["protein"],
        ligands=params["ligands"],
    )
    asked = client.post(url + "/agent", json=msg).json()
    assert not asked["jobs"] and asked["history"][-1]["action"] == "dock"
    manual = client.post(
        url + "/regions", json={"protein": params["protein"], "residues": ["A:ALA99"]}
    ).json()
    assert "A:ALA99" in manual[0]["contacts"]
    res = client.post(url + "/jobs", json={"approved": True, "plan": params})
    jid = res.json()["jobs"][0]["id"]
    cancelled = client.post(url + "/cancel/" + jid, json={})
    assert cancelled.json()["state"] == "cancelled"
    assert client.post(url + "/cancel/" + jid, json={}).status_code == 409
    assert agent.local("Export my research report").action == "export"
    assert agent.local("Highlight interacting residues").action == "contacts"
    assert agent.local("Compare results from both docking engines").action == "compare"
    assert agent.local("Export the docking report").action == "export"


def test_actual_redocking_and_export(client):
    url, p = start(client)
    r = client.post(url + "/jobs", json=dict(approved=True, plan=plan(p)))
    assert r.status_code == 202
    for _ in range(450):
        p = client.get(url).json()
        if p["state"] not in jobs.ACTIVE:
            break
        time.sleep(0.2)
    j = p["jobs"][0]
    assert j["state"] == "complete", j["logs"]
    assert j["comparisons"][0]["rmsd"] >= 0
    assert len(j["results"]) == 2
    assert {r["unit"] for r in j["results"]} == {"kcal/mol", "shape units"}
    for result in j["results"]:
        pose = result["poses"][0]
        assert 0 < pose["rmsd"] < 2.5, pose
        assert pose["validation"]["sanitization"]
        assert pose["contacts"] and result["seconds"] > 0 and result["peakMiB"] > 0
    with zipfile.ZipFile(io.BytesIO(client.get(url + "/export").content)) as z:
        manifest = json.loads(z.read("manifest.json"))
        for sha, ext in manifest["artifacts"].items():
            assert hashlib.sha256(z.read(f"artifacts/{sha}.{ext}")).hexdigest() == sha
        assert "reference RMSD" in z.read("report.txt").decode()
        assert "poses.pdbqt" in j["results"][0]["raw"]
        assert "posebusters.json" in j["results"][0]["raw"]
