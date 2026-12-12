import io
import json
import os
import re
from scientific import library
import zipfile
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import agent, chem, engines, jobs, sources, store


@asynccontextmanager
async def lifespan(app):
    store.migrate()
    stop = jobs.threading.Event()
    if not jobs.BROKER:
        jobs.threading.Thread(target=jobs.loop, args=(stop,), daemon=True).start()
    yield
    stop.set()


app = FastAPI(
    title="Quantein",
    version="1.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)
COOKIE = "quantein_session"


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method != "GET":
        if (
            request.headers.get("x-quantein") != "1"
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            return JSONResponse({"detail": "Use the same-origin Quantein client."}, 403)
        if (
            not request.headers.get("content-length", "").isdigit()
            or int(request.headers["content-length"]) > 6_000_000
        ):
            return JSONResponse({"detail": "Supply a request under 6 MB."}, 413)
    res = await call_next(request)
    res.headers.update({"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})
    return res


@app.exception_handler(ValueError)
def bad(request, exc):
    return JSONResponse({"detail": str(exc)[:420]}, 422)


def user(request: Request):
    a = store.account(request.cookies.get(COOKIE, ""))
    if not a:
        raise HTTPException(401, "Sign in to open this workspace.")
    return a["id"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Auth(Input):
    mode: Literal["start", "register", "login", "logout"] = "start"
    username: str = Field(default="", max_length=60)
    password: str = Field(default="", max_length=256)


@app.post("/api/session")
def session(form: Auth, request: Request, response: Response):
    old = request.cookies.get(COOKIE, "")
    if form.mode == "start" and not store.account(old):
        store.quota("guest:" + request.client.host, 45, 600)
    if form.mode in ("login", "register"):
        store.quota("auth:" + request.client.host, 30, 300)
        if len(form.username) < 3 or len(form.password) < 12:
            raise ValueError("Use a name of 3+ characters and a password of 12+ characters.")
    a, token = store.authenticate(store.account(old), form.mode, form.username, form.password, old)
    if not a:
        response.delete_cookie(COOKIE)
        return {"user": None}
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=os.getenv("SECURE_COOKIE") == "1",
        max_age=1209600,
    )
    projects = store.projects(a["id"])
    if not projects:
        p = chem.new_project(a["id"], "Lysozyme docking", True)
        with store.db(True) as sql:
            store.save(sql, a["id"], p, "create sample")
        projects = [p]
    return dict(
        user=a, projects=[dict(id=p["id"], name=p["name"]) for p in projects], project=projects[0]
    )


class Project(Input):
    name: str = Field(min_length=1, max_length=72)
    sample: bool = False


@app.post("/api/projects")
def create(body: Project, owner=Depends(user)):
    p = chem.new_project(owner, body.name, body.sample)
    with store.db(True) as sql:
        store.save(sql, owner, p, "create")
    return p


@app.get("/api/projects/{pid}")
def project(pid: str, owner=Depends(user)):
    with store.db() as sql:
        return store.get(sql, owner, pid)


def files(p):
    out = {
        a["sha"]: {"protein": "pdb", "sequence": "txt", "library": "smi"}.get(a["kind"], "sdf")
        for a in p["assets"]
    }
    out.update({a["original"]: "sdf" for a in p["assets"] if a.get("original")})
    for j in p["jobs"]:
        for name, sha in j.get("campaign", {}).get("artifacts", {}).items():
            out[sha] = name.split(".", 1)[-1]
        for r in j.get("results", []):
            for pose in r.get("poses", []):
                out[pose["sha"]] = "sdf"
            for path, sha in r.get("raw", {}).items():
                out[sha] = path.split(".")[-1]
    return out


@app.get("/api/projects/{pid}/files/{sha}")
def artifact(pid: str, sha: str, owner=Depends(user)):
    p = project(pid, owner)
    ext = files(p).get(sha)
    if not ext:
        raise HTTPException(404, "Unknown artifact.")
    return Response(
        store.read(owner, pid, sha),
        media_type="text/plain",
        headers={"Content-Disposition": f'attachment; filename="{sha[:12]}.{ext}"'},
    )


class Upload(Input):
    name: str = Field(min_length=1, max_length=96)
    kind: Literal["protein", "ligand", "library"]
    text: str = Field(min_length=4, max_length=5_000_000)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


@app.post("/api/projects/{pid}/upload")
def upload(pid: str, body: Upload, owner=Depends(user)):
    store.quota(owner + "upload", 50, 3600)
    p = project(pid, owner)
    meta = {}
    if body.kind == "library":
        meta["count"] = len(library.records(body.text))
    chem.add_asset(owner, p, body.name, body.kind, body.text, "Local upload", **meta)
    with store.db(True) as sql:
        store.save(sql, owner, p, "upload")
    return p


def asset(p, ident, kind):
    for a in p["assets"]:
        if a["id"] == ident and a["kind"] == kind:
            return a
    raise ValueError(f"Select a {kind} from this project.")


class Region(Input):
    protein: str
    residues: list[str] = Field(default_factory=list, max_length=80)


def regions(p, body, owner):
    a = asset(p, body.protein, "protein")
    lines = chem.protein(store.read(owner, p["id"], a["sha"]).decode())
    if not body.residues:
        return chem.pockets(lines)
    selected = [chem.coord(l) for l in lines if chem.residue(l) in body.residues]
    if not selected:
        raise ValueError("Select a residue in the current protein.")
    center = chem.np.mean(selected, 0).round(3)
    return [dict(center=center.tolist(), contacts=chem.contacts(center[None], chem.heavy(lines), 6))]


@app.post("/api/projects/{pid}/regions")
def pocket(pid: str, body: Region, owner=Depends(user)):
    store.quota(owner + "pocket", 60, 600)
    return regions(project(pid, owner), body, owner)


@app.get("/api/tools")
def tools(owner=Depends(user)):
    return engines.registry()


@app.get("/api/tools/adaptiveflow")
def catalog(owner=Depends(user)):
    manifest = json.loads((chem.ROOT / "third_party/adaptiveflow/manifest.json").read_text())
    enabled = engines.registry()
    return dict(
        pins=manifest["pins"],
        registrations=manifest["protocols"],
        supported={k: enabled[k] for k in ["afvs", "aflp", *library.MODES]},
        schemas={"plan": engines.Plan.model_json_schema(), "campaign": jobs.Screen.model_json_schema()},
    )


class Submit(Input):
    plan: engines.Plan
    screen: jobs.Screen | None = None
    approved: Literal[True]


@app.post("/api/projects/{pid}/jobs", status_code=202)
def submit(pid: str, body: Submit, owner=Depends(user)):
    store.quota(owner + "run", 24, 3600)
    with store.db(True) as sql:
        p = store.get(sql, owner, pid, True)
        jobs.add(p, body.plan, body.screen)
        store.save(sql, owner, p, "approve docking")
    jobs.notify()
    return p


def find_job(pid, jid, owner):
    match = next((j for j in project(pid, owner)["jobs"] if j["id"] == jid), None)
    if match is None:
        raise HTTPException(404, "Unknown job.")
    return match


@app.get("/api/projects/{pid}/jobs/{jid}")
def status(pid: str, jid: str, owner=Depends(user)):
    j = find_job(pid, jid, owner)
    return {
        k: j[k] for k in ("id", "state", "progress", "start", "finish", "logs", "campaign") if k in j
    }


@app.get("/api/projects/{pid}/jobs/{jid}/results")
def results(pid: str, jid: str, owner=Depends(user)):
    return find_job(pid, jid, owner)


@app.get("/api/projects/{pid}/jobs/{jid}/poses/{sha}")
def structure(pid: str, jid: str, sha: str, owner=Depends(user)):
    j = find_job(pid, jid, owner)
    if not any(p["sha"] == sha for r in j["results"] for p in r["poses"]):
        raise HTTPException(404, "Unknown pose.")
    return Response(
        store.read(owner, pid, sha),
        media_type="chemical/x-mdl-sdfile",
        headers={"Content-Disposition": f'attachment; filename="{sha[:12]}.sdf"'},
    )


@app.post("/api/projects/{pid}/cancel/{jid}")
def cancel(pid: str, jid: str, owner=Depends(user)):
    with store.db(True) as sql:
        p = store.get(sql, owner, pid, True)
        if p["state"] not in jobs.ACTIVE or p["jobs"][0]["id"] != jid:
            raise HTTPException(409, "Job is no longer active.")
        jobs.end(p, "cancelled", "Researcher cancelled this job.")
        store.save(sql, owner, p, "cancel")
    return p


@app.get("/api/projects/{pid}/export")
def report(pid: str, owner=Depends(user)):
    p = project(pid, owner)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        manifest = {**p, "artifacts": files(p), "registry": engines.registry()}
        z.writestr("manifest.json", json.dumps(manifest, indent=2))
        for sha, ext in files(p).items():
            z.writestr("artifacts/" + sha + "." + ext, store.read(owner, pid, sha))
        lines = [
            p["name"],
            "Quantein · computational research report",
            "",
            "Predicted poses and model-specific scores. No experimental affinity is inferred.",
            "Only the sample 181L benzene pair has a reference. RMSD in Å uses the receptor frame and 12 benzene permutations. Other pairwise comparisons use input atom order.",
            "Preparation uses model 1, ATOM records, blank or A alternates. Waters, cofactors and ions excluded. Check histidines, missing residues and protonation.",
            "Meeko uses RDKit to add ligand H with the input ionization state. Open Babel adds H at pH 7.4 by heuristic. Rigid search uses the supplied heavy-atom conformer. Proximity within 4.5 Å does not establish specific interactions.",
            "Checks flag distances below 70% of summed van der Waals radii, heavy bonds outside 0.9–2.3 Å or changed by over 0.18 Å, and nonbonded overlaps below 1.4 Å. PoseBusters dock checks are recorded separately. These are partial checks.",
            "See manifest.json for inputs, provenance, parameters, software, model and environment. Each file is named by SHA-256.",
            "",
        ]
        for j in p["jobs"]:
            lines.extend([j["id"] + " · " + j["state"], json.dumps(j["params"])])
            if "campaign" in j:
                c = j["campaign"]
                lines.extend(
                    [
                        "Screening " + json.dumps(c["settings"]),
                        "AFLP 4 conformers, upstream seed unset. Saved ligand.sdf for replay. Vina ranking within scored subset only.",
                    ]
                )
                for i, row in enumerate(c["rankings"], 1):
                    lines.append(f"{i}. {row['name']} · {row['score']} kcal/mol · {row['flags']} flags")
            for r in j["results"]:
                lines.append(f"{r['name']} / {r['engine']} / {r['seconds']} s / {r.get('error', '')}")
                for i, pose in enumerate(r["poses"], 1):
                    lines.append(
                        f"Pose {i} · {pose['score']} {r['unit']} · reference RMSD {pose['rmsd']} · clashes {pose['clashes']} · bond flags {pose['bonds']} · overlaps {pose['overlaps']} · {pose['sha']}"
                    )
                    if pose.get("validation") is not None:
                        bad = [key for key, v in pose["validation"].items() if v is False]
                        lines.append("PoseBusters failed checks · " + (", ".join(bad) or "none"))
            lines.extend(["Top-pose RMSD " + json.dumps(c) for c in j["comparisons"]])
        z.writestr("report.txt", "\n".join(lines))
    return Response(
        out.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="quantein-session.zip"'},
    )


class Public(Input):
    db: Literal["rcsb", "uniprot", "pubchem", "chembl"]
    query: str = Field(min_length=1, max_length=120)
    authorized: Literal[True]


@app.post("/api/search")
def search(body: Public, owner=Depends(user)):
    store.quota(owner + "public", 90, 600)
    return sources.search(body.db, body.query)


@app.post("/api/projects/{pid}/retrieve")
def retrieve(pid: str, body: Public, owner=Depends(user)):
    store.quota(owner + "public", 90, 600)
    p = project(pid, owner)
    sources.retrieve(owner, p, body.db, body.query)
    with store.db(True) as sql:
        store.save(sql, owner, p, "import " + body.db)
    return p


class Message(Input):
    text: str = Field(min_length=1, max_length=1200)
    protein: str = ""
    ligands: list[str] = Field(default_factory=list, max_length=48)
    residues: list[str] = Field(default_factory=list, max_length=80)
    center: tuple[float, float, float] | None = None
    qwen: bool = False
    pose: str = ""
    job: str = ""


@app.post("/api/projects/{pid}/agent")
def ask(pid: str, body: Message, owner=Depends(user)):
    store.quota(owner + "agent", 60, 600)
    p = project(pid, owner)
    job = (
        next((j for j in p["jobs"] if j["id"] == body.job), None)
        if body.job
        else next(iter(p["jobs"]), None)
    )
    tool, model = agent.route(body, p)
    action = tool.action
    payload = {}
    answer = "I can identify cavities, prepare a docking plan, inspect contacts, compare predictions or export your session."
    if action == "screen":
        asset(p, body.protein, "protein")
        n = re.search(r"\b(\d[\d,]*)\s*(?:compounds|molecules|candidates|ligands)", body.text, re.I)
        requested = int(n[1].replace(",", "")) if n and len(n[1]) <= 14 else None
        payload["requested"] = requested
        answer = (
            "Review an AdaptiveFlow campaign. Choose a local SMILES library of up to 10,000 rows. "
            "AFLP groups compounds by mass and logP. Vina pilot scores guide ATG selection. "
            "Approve up to 24 dockings plus four rigid cross-checks. Unscored compounds are excluded from rankings."
        )
        if requested and requested > 24:
            answer += f" Your request for {requested:,} exceeds the exhaustive docking budget. Review the smaller sample before approval."
    elif action == "rank":
        if not job:
            raise ValueError("Choose a job with measured poses first.")
        n = re.search(r"\b(\d{1,5})\b", body.text)
        limit = min(24, max(1, int(n[1]))) if n else 10
        rows = []
        for engine in job["params"]["engines"]:
            ranking = jobs.rank(job["results"], engine)
            if ranking:
                rows.append(f"{engine} · {min(limit, len(ranking))} of {len(ranking)} scored")
                rows.extend(
                    f"{i}. {r['name']} · {r['score']} {r['unit']} · {r['flags']} flags"
                    for i, r in enumerate(ranking[:limit], 1)
                )
        answer = (
            "\n".join(
                rows
                + [
                    "Top poses ranked within each protocol. Check flags and independent evidence before prioritizing experiments."
                ]
            )
            if rows
            else "No scored poses yet."
        )
    elif action == "dock":
        receptor = asset(p, body.protein, "protein")
        ligands = [asset(p, i, "ligand") for i in body.ligands]
        if not ligands:
            raise ValueError("Select at least one ligand in the explorer.")
        if len(ligands) > 8 or not all(a["ready"] for a in ligands):
            raise ValueError("Select up to eight 3D ligands.")
        available = engines.registry()
        other = "gnina" if available["gnina"]["available"] else "rigid"
        keys = ["afvs", other] if tool.engine in ("auto", "both") else [tool.engine]
        if any(not engines.registry()[k]["available"] for k in keys):
            raise ValueError("Requested engine unavailable. Check the model library.")
        payload["engines"] = keys
        answer = f"Review {len(ligands)} ligand(s) against {receptor['name']} using {', '.join(keys)}. "
        answer += " ".join(
            {
                "afvs": "AdaptiveFlow runs the locally validated Vina protocol on one CPU with empirical scoring and ligand torsion sampling.",
                "vina": "Vina uses empirical scoring and can sample ligand torsions.",
                "rigid": "Rigid search provides an independent shape baseline.",
                "gnina": "GNINA rescores poses with its configured CNN.",
            }[k]
            for k in keys
        )
        answer += " Confirm the binding region and settings to start."
    elif action == "pockets":
        hits = regions(p, Region(protein=body.protein, residues=body.residues), owner)
        payload["hits"] = hits
        answer = (
            f"Found {len(hits)} proposed region(s) from "
            + (
                "the selected residues."
                if body.residues
                else "enclosed grid points. These are geometric hypotheses."
            )
            + " Verify the region before docking."
        )
    elif action == "contacts":
        rec = asset(p, body.protein, "protein")
        possible = {
            x["sha"]
            for j in p["jobs"]
            if j["params"]["protein"] == rec["id"]
            for r in j["results"]
            for x in r["poses"]
        }
        if rec.get("ref"):
            possible.update(a["sha"] for a in p["assets"] if a["kind"] == "reference")
        if body.pose not in possible:
            raise ValueError("Display a predicted or reference pose on this receptor first.")
        lines = chem.heavy(chem.protein(store.read(owner, pid, rec["sha"]).decode()))
        payload["contacts"] = chem.contacts(
            chem.sdf(store.read(owner, pid, body.pose).decode())[0], lines
        )
        answer = (
            "Heavy atoms within 4.5 Å · "
            + (", ".join(payload["contacts"]) or "none")
            + ". Proximity alone does not establish a bond."
        )
    elif action == "search":
        payload.update(db=tool.source, query=tool.query[:120])
        answer = "Review the public query before sending it to the selected database."
    elif action == "compare":
        answer = agent.compare(job)
    elif action == "export":
        answer = "Preparing a private ZIP with inputs, recorded outputs and the execution manifest."
    item = dict(
        text=body.text,
        answer=answer,
        action=action,
        model=model,
        at=store.now(),
        context=body.model_dump(exclude={"text", "qwen"}),
        **payload,
    )
    with store.db(True) as sql:
        p = store.get(sql, owner, pid, True)
        p["history"] = p["history"][-59:] + [item]
        store.save(sql, owner, p, "agent " + action)
    return p
