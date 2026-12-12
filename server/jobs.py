"""Durable job records. Redis wakes distributed workers, DB claims serialize execution."""

import itertools
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pathlib import Path

from . import chem, engines, store

ACTIVE = {"running", "queued"}
BROKER = os.getenv("REDIS_URL")
TTL = 300


class Screen(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    pilot: int = Field(3, ge=1, le=12)
    budget: int = Field(6, ge=2, le=24)
    compare: int = Field(1, ge=0, le=4)
    mode: Literal["tranche_min_score", "tranche_ave_score"] = "tranche_min_score"
    maxMW: float = Field(500, ge=30, le=1000)
    maxLogP: float = Field(5, ge=-5, le=15)

    @model_validator(mode="after")
    def valid_counts(self):
        if self.pilot >= self.budget or self.compare > self.budget:
            raise ValueError(
                "Use a smaller pilot than the total budget and compare at most that budget."
            )
        return self


def add(p, plan, screen=None):
    tools = engines.registry()
    for key in plan.engines:
        if not tools[key]["available"] or (key != "rigid" and not tools[plan.prep]["available"]):
            raise ValueError("Engine or preparation adapter unavailable. Review Model library.")
    if p["state"] in ACTIVE or len(p["jobs"]) >= 30:
        raise ValueError("One active job and up to 30 jobs per project.")
    assets = {a["id"]: a for a in p["assets"]}
    if assets.get(plan.protein, {}).get("kind") != "protein":
        raise ValueError("Choose a receptor in the project.")
    if screen:
        lib = assets.get(plan.ligands[0], {})
        if len(plan.ligands) != 1 or lib.get("kind") != "library":
            raise ValueError("Choose one SMILES library in this project.")
        if plan.engines != (["afvs", "rigid"] if screen.compare else ["afvs"]):
            raise ValueError("Use AFVS for screening and optional rigid search for comparison.")
        if (
            screen.budget > lib["count"]
            or (screen.budget + screen.compare) * plan.effort > 96
            or plan.modes > 4
        ):
            raise ValueError("Check library size, 4-pose limit and 96 total effort quota.")
    if screen and len(json.dumps(p)) > 1_000_000:
        raise ValueError("Start a new project to reserve enough space for run history.")
    for key in [] if screen else plan.ligands:
        if assets.get(key, {}).get("kind") != "ligand" or not assets[key].get("ready"):
            raise ValueError("Select 3D ligands in this project. 2D records are view-only.")
    p["state"] = "queued"
    j = dict(
        id=store.uid(),
        state="queued",
        start=store.now(),
        params=plan.model_dump(mode="json"),
        results=[],
        logs=["Approved · waiting for a worker"],
        progress=0,
        comparisons=[],
        inputs={k: assets[k]["sha"] for k in [plan.protein, *plan.ligands]},
        tools={k: tools[k] for k in [*plan.engines, plan.prep, "rdkit", "bio", "checks", "posebusters"]},
    )
    if screen:
        j["campaign"] = dict(
            settings=screen.model_dump(),
            library=lib["name"],
            size=lib["count"],
            stage="Queued",
            artifacts={},
            rankings=[],
            stages=[],
        )
        for k in ("aflp", screen.mode):
            j["tools"][k] = tools[k]
    p["jobs"].insert(0, j)
    return j


def end(p, status, message):
    j = p["jobs"][0]
    p["state"] = j["state"] = status
    j["logs"].append(message)
    j["finish"] = store.now()


def notify():
    if BROKER:
        try:
            from redis import Redis

            r = Redis.from_url(BROKER, socket_timeout=1, socket_connect_timeout=1)
            r.lpush("quantein:pending", "work")
            r.ltrim("quantein:pending", 0, 999)
        except Exception:
            print("Broker unavailable. Jobs remain queued in the database.", flush=True)


def claim():
    with store.db(True) as sql:
        extra = " FOR UPDATE SKIP LOCKED" if store.URL else ""
        row = sql(
            "SELECT owner,body FROM projects WHERE state='queued' OR (state='running' AND updated<?) ORDER BY updated LIMIT 1"
            + extra,
            store.now() - (TTL + 90) * 1000,
        ).fetchone()
        if not row:
            return
        p = json.loads(row["body"])
        if p["state"] == "running":
            end(p, "failed", "Worker lease expired. Review the partial outputs and retry.")
            store.save(sql, row["owner"], p, "expired")
            return
        j = p["jobs"][0]
        p["state"] = j["state"] = "running"
        j["progress"] = 2
        j["logs"].append("Validating inputs · 1 CPU per engine")
        j["environment"] = engines.environment()
        store.save(sql, row["owner"], p, "claim")
        return row["owner"], p, j


def update(owner, p, j, change):
    with store.db(True) as sql:
        current = store.get(sql, owner, p["id"], True)
        if current["state"] != "running" or current["jobs"][0]["id"] != j["id"]:
            return False
        change(current, current["jobs"][0])
        store.save(sql, owner, current, "worker")
        return True


def sandbox(owner, p, j, d, module):
    tmp = str(d)
    start = time.monotonic()
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in (
            "PATH",
            "TMPDIR",
            "LD_LIBRARY_PATH",
            "SYSTEMROOT",
            "GNINA_MODEL",
            "GNINA_VERSION",
            "GNINA_APPROVED",
        )
    }
    env.update(HOME=tmp, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1")
    with (d / "output.log").open("w") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", module, tmp],
            env=env,
            cwd=chem.ROOT,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
        try:
            while proc.poll() is None:
                time.sleep(0.2)
                with store.db() as sql:
                    state = store.get(sql, owner, p["id"])
                if state["state"] != "running" or state["jobs"][0]["id"] != j["id"]:
                    return False
                if time.monotonic() - start > TTL:
                    raise TimeoutError("Engine exceeded 300 seconds.")
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
    if proc.returncode:
        message = (d / "output.log").read_text(errors="replace").strip().splitlines()
        raise ValueError((message[-1] if message else "Worker exited without output.")[:350])
    return True


def execute(owner, p, j, lig, engine):
    params = j["params"]
    receptor = next(a for a in p["assets"] if a["id"] == params["protein"])
    ref = bool(receptor.get("ref") and lig.get("ref"))
    with tempfile.TemporaryDirectory(prefix="quantein-") as tmp:
        d = Path(tmp)
        (d / "input.pdb").write_bytes(store.read(owner, p["id"], receptor["sha"]))
        payload = dict(engine=engine, plan=params, benchmark=ref)
        if lig.get("sha"):
            (d / "input.sdf").write_bytes(store.read(owner, p["id"], lig["sha"]))
        else:
            payload["candidate"] = lig
        (d / "request.json").write_text(json.dumps(payload))
        if not sandbox(owner, p, j, d, "server.engines"):
            return
        r = json.loads((d / "result.json").read_text())

        def output(path):
            if Path(path).name != path:
                raise ValueError("Invalid artifact path.")
            return store.put(owner, p["id"], (d / "outputs" / path).read_bytes())

        for pose in r["poses"]:
            pose["sha"] = output(pose.pop("path"))
        r["raw"] = {name: output(name) for name in r["raw"]}
        return r


def rank(results, engine="afvs"):
    valid = [r for r in results if r["engine"] == engine and r["poses"]]
    rows = []
    for r in valid:
        top = r["poses"][0]
        flags = (
            top["overlaps"]
            + top["bonds"]
            + top["clashes"]
            + sum(v is False for v in top["validation"].values())
        )
        rows.append(
            dict(
                ligand=r["ligand"],
                name=r["name"],
                score=top["score"],
                flags=flags,
                sha=top["sha"],
                unit=r["unit"],
                engine=engine,
            )
        )
    return sorted(rows, key=lambda r: (-r["score"] if engine == "gnina" else r["score"], r["ligand"]))


def library_stage(owner, p, j, stage, payload):
    if not update(owner, p, j, lambda _, job: job["campaign"].update(stage=stage)):
        return
    with tempfile.TemporaryDirectory(prefix="quantein-atg-") as tmp:
        d = Path(tmp)
        start = time.monotonic()
        if payload["action"] == "classify":
            (d / "input.smi").write_bytes(
                store.read(owner, p["id"], j["inputs"][j["params"]["ligands"][0]])
            )
        (d / "request.json").write_text(json.dumps(payload, allow_nan=False))
        if not sandbox(owner, p, j, d, "scientific.library"):
            return
        result = json.loads((d / "result.json").read_text())
        artifacts = {
            path.name: store.put(owner, p["id"], path.read_bytes()) for path in (d / "outputs").iterdir()
        }

        def finish(_, job):
            c = job["campaign"]
            c["artifacts"].update(artifacts)
            c["stages"].append(dict(stage=stage, seconds=round(time.monotonic() - start, 3)))
            if payload["action"] == "classify":
                c.update(counts=result["counts"], pilot=[r["id"] for r in result["sample"]])
                msg = f"{result['counts']['eligible']} eligible across {result['counts']['tranches']} tranches"
            else:
                c.update(selected=[r["id"] for r in result])
                msg = f"{len(result)} additional candidates selected"
            job["logs"].append(stage + " · " + msg)

        return result if update(owner, p, j, finish) else None


def run_one(owner, p, j, lig, engine, stage, total):
    name = f"{stage} · {j['tools'][engine]['name']} · {lig['name']}"

    def announce(_, job):
        job["logs"].append("Running " + name)
        if "campaign" in job:
            job["campaign"]["stage"] = stage

    if not update(owner, p, j, announce):
        return
    start = time.monotonic()
    try:
        r = execute(owner, p, j, lig, engine)
        if r is None:
            return
    except Exception as e:
        r = dict(error=str(e)[:400], poses=[], seconds=round(time.monotonic() - start, 3))
    r.update(
        engine=engine, ligand=lig["id"], name=lig["name"], unit=j["tools"][engine]["unit"], stage=stage
    )
    if "campaign" in j:
        r.update(tranche=lig["tranche"], smiles=lig["smiles"])

    def finish(_, job):
        job["progress"] = max(2, round(99 * (len(job["results"]) + 1) / total))
        for prev in job["results"]:
            if prev["ligand"] != lig["id"] or not prev["poses"] or not r["poses"]:
                continue

            def xyz(res):
                return chem.sdf(store.read(owner, p["id"], res["poses"][0]["sha"]).decode())[0]

            job["comparisons"].append(
                dict(
                    ligand=lig["id"],
                    a=prev["engine"],
                    b=engine,
                    rmsd=chem.rmsd(xyz(prev), xyz(r), bool(lig.get("ref"))),
                )
            )
        job["results"].append(r)
        if "campaign" in job:
            job["campaign"]["rankings"] = rank(job["results"])
        job["logs"].append(
            name + " · " + (r.get("error") or f"{len(r['poses'])} poses · {r['seconds']:.2f} s")
        )

    return r if update(owner, p, j, finish) else None


def campaign(owner, p, j):
    cfg = j["campaign"]["settings"]
    total = cfg["budget"] + cfg["compare"]
    library = library_stage(
        owner,
        p,
        j,
        "AFLP filtering",
        dict(action="classify", settings={**cfg, "seed": j["params"]["seed"]}),
    )
    if library is None:
        return
    if not library["sample"]:
        raise ValueError("No eligible compounds after filtering.")
    scores = []
    hits = {}
    for stage in ("Pilot", "Primary"):
        if stage == "Pilot":
            batch = library["sample"]
        else:
            batch = library_stage(
                owner,
                p,
                j,
                "ATG selection",
                dict(
                    action="select",
                    held=library["held"],
                    scores=scores,
                    mode=cfg["mode"],
                    count=cfg["budget"] - len(library["sample"]),
                ),
            )
            if batch is None:
                return
        for lig in batch:
            r = run_one(owner, p, j, lig, "afvs", stage, total)
            if r is None:
                return
            if r["poses"]:
                hits[lig["id"]] = (r, {**lig, "sha": r["raw"]["ligand.sdf"]})
                if stage == "Pilot":
                    scores.append(
                        dict(
                            Tranche=lig["tranche"],
                            Collection=lig["id"],
                            LigandAFID=lig["id"],
                            ScoreMin=r["poses"][0]["score"],
                        )
                    )
    for row in rank([result for result, _ in hits.values()])[: cfg["compare"]]:
        if run_one(owner, p, j, hits[row["ligand"]][1], "rigid", "Cross-check", total) is None:
            return


def work(owner, p, j):
    params = j["params"]
    if "campaign" in j:
        try:
            campaign(owner, p, j)
        except (ValueError, TimeoutError) as err:
            message = str(err)[:350]
            update(owner, p, j, lambda proj, job: end(proj, "failed", message))
            return
    else:
        compounds = [next(a for a in p["assets"] if a["id"] == i) for i in params["ligands"]]
        pairs = list(itertools.product(compounds, params["engines"]))
        for lig, engine in pairs:
            if run_one(owner, p, j, lig, engine, "Dock", len(pairs)) is None:
                return

    def done(current, job):
        total = len(job["results"])
        n = sum("error" in r for r in job["results"])
        status = "complete" if not n else "failed" if n == total else "partial"
        job["progress"] = 100
        if "campaign" in job:
            c = job["campaign"]
            c["stage"] = "Finished"
            job["logs"].append(
                f"{len(c['rankings'])} ranked of {c['size']} input rows. Only scored candidates ranked."
            )
        end(current, status, f"{total - n}/{total} runs completed. Scores are predictions only.")

    update(owner, p, j, done)


def loop(stop):
    while not stop.is_set():
        try:
            item = claim()
            if item:
                try:
                    work(*item)
                except Exception:
                    traceback.print_exc()
                    update(*item, lambda p, j: end(p, "failed", "Worker failed. Check the server log."))
                continue
            if BROKER:
                from redis import Redis

                Redis.from_url(BROKER, socket_timeout=6, socket_connect_timeout=2).brpop(
                    "quantein:pending", timeout=3
                )
            else:
                stop.wait(0.5)
        except Exception:
            traceback.print_exc()
            stop.wait(3)


if __name__ == "__main__":
    loop(threading.Event())
