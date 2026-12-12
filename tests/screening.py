"""Run a small, local L99A screen with labels held out until after all scoring."""

import json
import os
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient
from server import jobs, store
from server.api import app
from tests.test_workspace import headers, start, plan

DATA = Path(__file__).parent / "data"


def submit_screen(client, url, p, budget=6, compare=1, mode="tranche_min_score", pilot=3):
    uploaded = client.post(
        url + "/upload", json=dict(name="L99A.smi", text=(DATA / "l99a.smi").read_text(), kind="library")
    )
    assert uploaded.status_code == 200, uploaded.text[:200]
    ref = uploaded.json()["assets"][-1]["id"]
    body = plan(p)
    body.update(ligands=[ref], engines=["afvs", "rigid"] if compare else ["afvs"], modes=2)
    screen = dict(budget=budget, pilot=pilot, compare=compare, mode=mode)
    response = client.post(url + "/jobs", json=dict(approved=True, plan=body, screen=screen))
    assert response.status_code == 202, response.text[:200]
    path = url + "/jobs/" + response.json()["jobs"][0]["id"]
    for _ in range(1100):
        info = client.get(path).json()
        if info["state"] not in jobs.ACTIVE:
            break
        time.sleep(0.2)
    j = client.get(path + "/results").json()
    assert j["state"] == "complete", j["logs"]
    return path, j


def evaluate(job):
    labels = json.loads((DATA / "labels.json").read_text())
    positive = set(labels["positive"])
    negative = set(labels["negative"])
    assert not positive & negative
    all_names = positive | negative
    assert all_names == {line.split()[1] for line in (DATA / "l99a.smi").read_text().splitlines()}
    c = job["campaign"]
    ranked = c["rankings"]
    k = 3
    assert len(ranked) >= k and len({r["name"] for r in ranked}) == len(ranked)
    assert all(r["name"] in all_names for r in ranked)
    assert len(ranked) == k or ranked[k]["score"] != ranked[k - 1]["score"], "Tied cutoff, review EF."
    hits = sum(row["name"] in positive for row in ranked[:k])
    return dict(
        settings=c["settings"],
        params=job["params"],
        library=c["size"],
        source=labels["source"],
        environment=job["environment"],
        eligible=c["counts"],
        stages=c["stages"],
        pilot=c["pilot"],
        primary=c["selected"],
        scored=len(ranked),
        positives=len(positive),
        hitsAt3=hits,
        EF3=(hits / k) / (len(positive) / len(all_names)),
        failures=sum(bool(r.get("error")) for r in job["results"]),
        wallSeconds=(job["finish"] - job["start"]) / 1000,
        comparisons=job["comparisons"],
        rankings=ranked,
        records=[
            {k: r[k] for k in ["name", "engine", "stage", "tranche", "cpuSeconds", "peakMiB", "seconds"]}
            for r in job["results"]
        ],
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["ALLOW_GUEST"] = "1"
        store.HOME, store.URL, store.BUCKET, jobs.BROKER = Path(tmp), "", None, None
        with TestClient(app, headers=headers) as client:
            url, p = start(client)
            _, adaptive = submit_screen(client, url, p)
            print("Adaptive", len(adaptive["campaign"]["rankings"]), flush=True)
            _, full = submit_screen(client, url, p, budget=12, compare=0)
            assert len(full["campaign"]["rankings"]) == 12
            report = {"adaptive": evaluate(adaptive), "exhaustive": evaluate(full)}
            Path(".local").mkdir(exist_ok=True)
            session = client.get(url + "/export")
            session.raise_for_status()
            Path(".local/adaptiveflow-screening.zip").write_bytes(session.content)
            Path("docs/enrichment.json").write_text(json.dumps(report, indent=2) + "\n")
