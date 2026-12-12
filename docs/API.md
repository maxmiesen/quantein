# API guide

The [local OpenAPI schema](http://127.0.0.1:8765/api/openapi.json) and [interactive docs](http://127.0.0.1:8765/api/docs) describe request bodies. The web client uses the same routes behind port 3000. Use a cookie jar and the header `X-Quantein: 1` on all POST requests, including login. The interactive docs do not automatically add this header. JSON is limited to 6 MB. The session cookie is HTTP-only, SameSite Strict and scoped to the server. Never log it.

| Method and path | Purpose |
|---|---|
| POST /api/session | Use mode start, login, register or logout. Login and register take username and password. A session returns the current project and project list. |
| POST /api/projects | Create with name and optional sample boolean. |
| GET /api/projects/{id} | Read a project and poll its newest job. Returns 404 outside the owner account. |
| GET /api/tools/adaptiveflow | Read pinned commits, all upstream registrations, supported subset and validated input schemas. |
| GET /api/tools | List versions, constraints, limitations and deployment eligibility. |
| POST /api/search | Public query with db, query and authorized set to true. Sources are rcsb, uniprot, pubchem and chembl. |
| POST /api/projects/{id}/retrieve | Same fields as search with the accession as query. |
| POST /api/projects/{id}/upload | Supply name, kind (protein, ligand or library), and file text as JSON. |
| POST /api/projects/{id}/regions | Supply protein ID and optional residues such as A:ALA99. Empty selection runs the grid search. |
| POST /api/projects/{id}/agent | Text plus selected protein, ligands, center, residues, job and pose hash. qwen is opt-in. The project history contains the validated action. |
| POST /api/projects/{id}/jobs | Supply approved true and the plan below. Returns HTTP 202. |
| GET /api/projects/{id}/jobs/{job} | Poll state, logs, progress and campaign summary. |
| GET /api/projects/{id}/jobs/{job}/results | Read one job with current results, tools, input hashes and comparisons. |
| GET /api/projects/{id}/jobs/{job}/poses/{sha256} | Download SDF bytes after verifying project ownership and job membership. |
| POST /api/projects/{id}/cancel/{job} | Pass an empty JSON object. Any completed ligand outputs remain visible. |
| GET /api/projects/{id}/files/{sha256} | Fetch a referenced input or output with an integrity check. |
| GET /api/projects/{id}/export | Download a private session ZIP. |

Example job body using IDs from the current project

```json
{
  "approved": true,
  "plan": {
    "protein": "<protein-id>",
    "ligands": ["<ligand-id>"],
    "engines": ["afvs", "rigid"],
    "center": [26.911, 6.126, 4.179],
    "size": 12,
    "effort": 2,
    "modes": 4,
    "seed": 41,
    "prep": "meeko"
  }
}
```

Once queued, the project state changes to running and then complete, partial, cancelled or failed. Read each result's error before accessing poses. The jobs array is newest first. Each job retains the plan, resource usage, tool registry snapshot, input hashes and top-pose comparisons. Each pose references an SDF by SHA-256. ZIP files use `artifacts/<hash>.<extension>`. The manifest maps each hash to an extension and preserves the raw output filenames within each result.

For a minimal client exercising public search, retrieval, planning, submission and polling, see [the live integration test](../tests/public.mjs).

## Python client

The [client](../scientific/client.py) takes a trusted self-hosted API URL. The example uses the default local guest session and its initial 181L project. A registered account can use client.start(username, password). Review the plan before passing approval.

```python
import time
from pathlib import Path
from scientific.client import Quantein

client = Quantein()
project = client.start()["project"]
pid = project["id"]
protein = next(a for a in project["assets"] if a.get("code") == "181L")
benzene = next(a for a in project["assets"] if a["name"] == "Benzene")
plan = dict(protein=protein["id"], ligands=[benzene["id"]], engines=["afvs"],
            center=[26.911, 6.126, 4.179], size=12, modes=4, effort=2, seed=41, prep="meeko")
jid = client.submit(pid, plan, approved=True)
while client.status(pid, jid)["state"] in {"queued", "running"}:
    time.sleep(1)
job = client.results(pid, jid)
if job["state"] != "complete":
    raise RuntimeError(job["logs"])
sha = job["results"][0]["poses"][0]["sha"]
Path("top.sdf").write_bytes(client.structure(pid, jid, sha))
```

For an adaptive campaign, upload an ASCII library and pass its single asset ID in plan.ligands. The library remains private. Each job records the ID of every attempted row, canonical SMILES, tranche, stage and outcome. Cross-checks reuse the selected Vina ligand input.

```python
project = client.request(f"projects/{pid}/upload", {
    "kind": "library", "name": "L99A.smi",
    "text": Path("tests/data/l99a.smi").read_text()
})
plan.update(ligands=[project["assets"][-1]["id"]], engines=["afvs", "rigid"])
screen = dict(mode="tranche_min_score", pilot=3, budget=6, compare=1, maxMW=500, maxLogP=5)
jid = client.submit(pid, plan, approved=True, screen=screen)
```

Choose tranche_ave_score for the mean of observed pilot scores within a tranche. Set compare to zero and engines to ["afvs"] for Vina only. Read campaign.rankings in the results response. Call client.cancel(pid, jid) for a queued or running job. The agent returns a plan for review. Only the approved jobs endpoint starts computation.
