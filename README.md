# quantein

An interactive, private workspace for small protein–ligand docking studies. The first project opens the experimental T4 lysozyme L99A complex [PDB 181L](https://www.rcsb.org/structure/181L) and its bound benzene. No predictions are preloaded.

The default Vina route runs pinned AdaptiveFlow-VS source locally. Quantein owns the queue, storage, authentication and interface. [Integration and measured benchmarks](docs/ADAPTIVEFLOW.md) · [Usage and redistribution obligations](LICENSE-NOTES) · [Python API](docs/API.md)

## Start locally

Use macOS or Linux with Node.js 24+ and npm, Git, and [uv](https://docs.astral.sh/uv/). From the checkout, run

```sh
npm run dev
```

Open [localhost:3000](http://localhost:3000). The first launch syncs a Python 3.12 environment from `uv.lock`, installs the web lockfile if needed, and checks out a pinned Webina build with SHA-256 verification. It needs Internet access to package registries and GitHub. No model weights, cloud resources or subscriptions are required. Uvicorn listens on loopback port 8765. The UI proxies `/api`. Stop both processes with Ctrl+C.

Each new browser session starts a private guest account. Register in **Account** before clearing cookies or switching devices. Guest sessions expire in 14 days. Research data stays in `.local/research.sqlite` and `.local/objects`. Back up both together. Keep the development server on loopback.

## Run a study

1. Start with **Lysozyme docking** or open **Projects** in the header to create an empty project.
2. **Import structures** accepts private PDB and single-record V2000 SDF/MOL uploads. Search RCSB PDB for an experimental structure, UniProt for sequences with PDB links, PubChem for 3D compounds or ChEMBL for molecules and assay metadata. Public lookups send the displayed query and accession to that source. Uploads and existing structures are never sent to these lookup services.
3. Select the receptor, then check up to eight candidate molecules. Clicking a molecule shows its isolated geometry. **Show complex** returns to the receptor. The bundled benzene and toluene use idealized 3D ring geometry. The dark ligand initially shown in the complex is the deposited crystal pose.
4. Drag to rotate, use the wheel to zoom and use Shift-drag to pan. Click protein residues to add them to the conversation. The ruler measures the distance between two picked atoms. Choose ball-and-stick for explicit atoms. The focus button centers the current site.
5. Ask “Identify binding pockets” for grid-based geometric suggestions, or select residues and use **Use residues**. The supplied 181L test starts with the known benzene centroid. Clear any selection and reselect the protein to restore that center.
6. Ask “Run both docking engines and compare their predictions.” Review the box, ligands, preparation and engines. Press **Approve & run** to submit. The console tracks pending jobs and supports cancellation. AdaptiveFlow calls AutoDock Vina. The other CPU method is a custom experimental rigid-body baseline. Direct Vina remains available as a regression control. GNINA is separately gated and unverified.
7. In **Pose comparison**, choose a pose to see contacts, geometric flags and individual PoseBusters checks. Select a pair to overlay top poses. The crystal toggle is available for the bundled reference. Ask “Compare these results” for a summary derived from the selected job. The **Benchmarks** view reports local measurements.
8. **Export** saves a ZIP with the project manifest, history, raw outputs, structures, pose files, inputs and a plain-text report. Treat exports as sensitive.

## Screen a local library

Choose **Screen library** under Docking jobs or ask the agent to screen a library. Upload [the 12-row sample](tests/data/l99a.smi) or a private SMILES file. Review the receptor, binding region, pilot, total Vina budget and rigid cross-check count. Approve the job. The default pilot uses three compounds and the primary selection can add three more. Ask “Show me the 20 most promising candidates” to see measured rankings. Click a candidate in Pose comparison to inspect its structure. The report includes the original library, preparation artifacts and selection history.

The local configuration accepts up to 10,000 library rows with a maximum of 24 Vina attempts per approved campaign. A small sample can miss strongly scoring candidates. See the [measured enrichment comparison](docs/ADAPTIVEFLOW.md#experimental-screening-subset).

## Agent

The initial **Local commands** mode is a deterministic intent parser. It handles a bounded vocabulary and needs no LLM. To opt in to [Qwen3 4B Instruct](https://ollama.com/library/qwen3:4b-instruct) with local Ollama, download the model separately (about 2.5 GB).

```sh
ollama pull qwen3:4b-instruct
```

Start Ollama and choose **Agent settings → Qwen 3 · local Ollama**. The server uses [structured JSON output](https://docs.ollama.com/capabilities/structured-outputs), validates the selected action, and generates scientific summaries from stored values. Invalid model responses fail visibly. The model never provides executable commands, edits job parameters or authorizes a run. Only enable a trusted local endpoint. The prompt, public accession codes, selections, center, tool availability, recent operation names, job states and top scores are included. Coordinate files are excluded. The local Python server reads exported environment variables. The Compose template reads `.env` for deployment. Qwen inference has not been exercised on this Mac.

## Validate

Run these from the checkout with the app running. Browser checks use a fresh account and submit an ordinary batch and a small adaptive campaign. The live test contacts public databases and submits two further calculations.

```sh
.venv/bin/python -m pytest -q
npm --prefix web test
npm --prefix web run typecheck
npm --prefix web run build
web/node_modules/.bin/playwright install chromium
npm run dev -- --check
npm run dev -- --public-test
```

The first CI step can use `npm run dev -- --setup-only` to install without launching. See [methods and measured runs](docs/SCIENCE.md), [API guide](docs/API.md), [deployment](docs/DEPLOYMENT.md) and [license inventory](docs/LICENSES.md).

Research use requires independent validation. Docking scores depend on preparation and search settings. No clinical efficacy, experimental affinity or therapeutic target is established here.
