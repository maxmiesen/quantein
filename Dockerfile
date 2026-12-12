FROM node:24-bookworm-slim AS webdeps
WORKDIR /app/web
COPY web/package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund

FROM webdeps AS web
ENV NEXT_TELEMETRY_DISABLED=1 API_ORIGIN=http://api:8765
COPY web/ ./
RUN npm run build && chown -R node:node .next
USER node
CMD ["./node_modules/.bin/next","start","--hostname","0.0.0.0","--port","3000"]

FROM debian:bookworm-slim AS webina
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates git
WORKDIR /opt/webina
COPY scripts/webina.lock /tmp/checksums
RUN git init && git fetch --depth 1 https://github.com/durrantlab/webina.git 4230729e7dad197b4c77912dffe30c8bcdd492ba && git checkout --detach FETCH_HEAD && cd src && sha256sum -c /tmp/checksums

FROM python:3.12-slim-bookworm AS science
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_DIR=/data OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 HOME=/tmp
COPY --from=webdeps /usr/local/bin/node /usr/local/bin/node
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 libxrender1 libxext6 libsm6 libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock && pip check && python -c "import rdkit, meeko, posebusters, psycopg"
COPY --from=webdeps /app/web/node_modules/@rdkit ./web/node_modules/@rdkit
COPY --from=webina /opt/webina/src/Webina/ .local/vendor/webina/src/Webina/
COPY --from=webina /opt/webina/src/pdbqt_convert/ .local/vendor/webina/src/pdbqt_convert/
COPY --from=webina /opt/webina/LICENSE.md .local/vendor/webina/LICENSE.md
COPY LICENSE-NOTES ./
COPY third_party/adaptiveflow/ third_party/adaptiveflow/
COPY scientific/ scientific/
COPY server/ server/
COPY scripts/ scripts/
RUN python scripts/verify_sources.py && test -x scientific/bin/vina && python -c "from third_party.adaptiveflow.VS.tools.templates import afvs_run as vs; from third_party.adaptiveflow.LP.tools import aflp_run as lp; import pyarrow, IPython; assert 'vina' in vs.DOCKING_PROGRAMS"
RUN useradd --uid 10001 --no-create-home research && mkdir /data && chown research /data && node --version
USER research
CMD ["python","-m","uvicorn","server.api:app","--host","0.0.0.0","--port","8765"]
