# Operations

## Local

Use `npm run dev` on macOS or Linux. It starts a Next.js client and a FastAPI process with an embedded polling worker. No Redis or Docker installation is required locally. Use a single local server on port 8765. The server does not read `.env` in development. Export optional settings into the shell first.

| Variable | Default and purpose |
|---|---|
| DATA_DIR | .local for SQLite and objects |
| DATABASE_URL | Empty for SQLite. A PostgreSQL connection URI switches the store to psycopg. |
| REDIS_URL | Empty for embedded dispatch. A Redis-compatible URL requires a separate worker process. |
| ALLOW_GUEST | 1 locally, 0 in Compose |
| SECURE_COOKIE | Set 1 behind HTTPS. Default 0 for loopback HTTP. |
| OLLAMA_URL | http://127.0.0.1:11434 locally. Use only an authorized private deployment. |
| QWEN_MODEL | qwen3:4b-instruct |
| GNINA_APPROVED, GNINA_VERSION, GNINA_MODEL | All required for an operator-provisioned GNINA. Default disabled. |
| S3_BUCKET, S3_ENDPOINT | Optional alternative artifact backend. Requires boto3 and credentials via the standard provider chain. Unverified. |

## Container stack

Requires Docker Engine with Compose v2 and Internet access at build time. Stop any local server using port 3000. Use a fresh `.env` with a unique random hexadecimal PostgreSQL password. Preserve any existing deployment's credentials.

```sh
cp -n .env.example .env
openssl rand -hex 32
# Set POSTGRES_PASSWORD in .env to the generated value.
docker compose up --build
```

Visit http://localhost:3000 and register. Compose binds the frontend to loopback and keeps PostgreSQL, Valkey and the backend off host ports. Guest access is disabled. API startup applies the bootstrap migration. The worker starts after the API health check. The development and Compose stores are independent. Use `docker compose down` to stop without dropping volumes. Keep database and artifact backups in sync.

The registry and worker share a Python image, built from the pinned Python export and the same Webina revision as local development. Code runs as UID 10001 with a read-only root, a writable temporary filesystem, a shared artifact volume, no additional Linux capabilities, and configured memory, process and CPU limits. The worker joins the internal network only. The API has outbound connectivity for the four public databases. A Docker host running local Ollama may require additional network configuration. Never expose Ollama publicly.

The stack has been syntax-checked only. Docker was unavailable on the development Mac. The host also blocked shared memory when starting an isolated PostgreSQL test cluster. PostgreSQL, Valkey, Docker image builds, optional S3 and multi-worker execution remain unverified. Run the integration suite in staging before deployment.

## Scheduling and storage

The database is the durable queue. Valkey carries wake-ups with no scientific payload. A worker claims one project with an exclusive transaction and PostgreSQL SKIP LOCKED or SQLite BEGIN IMMEDIATE. Each engine and ligand combination runs in a separate child process in a private temporary directory. Managed children receive an environment allowlist without database or storage credentials. The parent checks cancellation and kills the process group on timeout. The 300 s limit applies to each engine and ligand pair. A stale claim is failed after 390 s without project updates. Retry by submitting the plan again. Finished pairs from earlier attempts remain separate.

Limits include one active job per project, 30 jobs per project, 24 submissions per account per hour, 48 assets per project, 5 MB per file, up to 8 ligands, 1–9 poses, effort 1–12, box edge 8–26 Å and effort × ligands × engines up to 96. A project snapshot is limited to 1.5 MB. Raw files are stored separately by owner, project and SHA-256. The S3 adapter requests server-side AES256. To evaluate it outside Compose use `uv sync --locked --extra s3`, start Uvicorn and the worker manually, and grant only scoped bucket permissions. The default Docker image does not include boto3 or external worker networking.

## Security and release gates

This is a local research build. It supports password hashing with scrypt, random hashed sessions, scoped artifact access, per-project checks, audit events and input limits. It is not ready for an untrusted public multi-tenant deployment.

- Terminate HTTPS at a trusted reverse proxy, enforce allowed hosts and origins, set SECURE_COOKIE=1, disable guests and gate registration. Add account recovery, revocation and institutional access policy. Keep credentials out of source control.
- Review native parsing and malicious file risks. File validation and database retrieval also run in the API process. The separate scientific process shares its parent worker's container and mounted storage. Use a separate sandbox and short-lived scoped credentials per tenant for sensitive shared infrastructure.
- Apply upload limits at the proxy, enforce per-tenant disk, CPU and retention budgets, encrypt volumes and backups, isolate database roles, and protect audit logs. Do not expose the Redis-compatible service externally. Test restore, eviction, cancellation and interrupted jobs.
- Only explicit searches and approved public imports call external data providers. Treat database text as data. The LLM receives bounded context on opt-in and can return only enumerated actions, with no shell interface. Check actual network policy and logs before processing proprietary data.
- Review third-party licenses and model rights before distributing images. Use a tested Linux build for GNINA, verify the exact binary and built-in CNN, then set GNINA_APPROVED=1, GNINA_VERSION and GNINA_MODEL on both API and worker. The adapter uses CPU rescoring and checks ligand identity and CNNscore. It has not run here. The supplied image and Compose stack omit GNINA.
- Validate against representative licensed reference sets, including negative controls and repeat seeds. The small local reference set cannot establish general screening performance.

## Development

The API, tool registry, numerical code, worker and persistence live in `server/`. Add a new docking method to the Plan enum and registry in `engines.py`, define version and eligibility checks, return mapped coordinates and method-specific scores, preserve raw artifacts and add a reference test. Update client labels and ranking semantics. Additional tool categories can reuse project ownership, artifact storage and scheduling. No pathway, generation, dynamics or quantum engines are installed.

Keep `uv.lock`, `requirements.lock`, `web/package-lock.json` and `scripts/webina.lock` in sync. Refresh the Python container export using `uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.lock`. The CI workflow exercises the local path. The optional live public-data test stays outside CI.

## AdaptiveFlow worker verification

The science image includes Quantein's bridge, the retained upstream tree, both GPL texts and LICENSE-NOTES. Setup and Docker build verify the offline manifest. The bootstrap script never clones AdaptiveFlow. The Python pins are from uv.lock. The current image also uses Debian packages, base-image tags and an exact Webina Git revision. For long-term repeatability archive the built image by digest and retain all corresponding sources and dependency caches under approved terms. Do not publish it without the release review.

The following commands exercise the real offline Vina, ATG and AFLP paths under container restrictions.

```sh
docker build --target science -t quantein-science:check .
docker run --rm --network none --read-only --tmpfs /tmp:mode=1777 --cap-drop ALL \
  --mount type=bind,source="$PWD/tests",target=/app/tests,readonly \
  quantein-science:check python -m tests.docker_smoke
```

For additional independent projects, use `docker compose up --scale worker=2` after sizing the host. Per-project work is serialized. Restrict backups and exported sessions as sensitive data. Keep only one migration writer on startup. The local host passed the smoke script and SQLite integration tests. Docker, the network-isolated Linux image, PostgreSQL/Valkey, S3 and GPU execution have not been validated on this host. CI includes the image smoke test. See [AdaptiveFlow](ADAPTIVEFLOW.md) for upgrade review and rollback.
