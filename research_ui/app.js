import { describeGeometry, drawGeometry } from "./geometry.js";
import { interpretResult } from "./interpretation.js";

const byId = (id) => document.getElementById(id);
const pages = ["molecules", "experiments", "results"];
const backends = { numpy: "NumPy", pennylane: "PennyLane", qiskit: "Qiskit", cudaq: "CUDA-Q" };
const providers = { ibm: "IBM Quantum", braket: "Amazon Braket", azure: "Azure Quantum" };
const presetLabels = {
  h2: ["H₂", "Hydrogen"],
  "h2-stretched": ["H₂", "Stretched hydrogen"],
  "heh-plus": ["HeH⁺", "Helium hydride"],
  "h2-plus": ["H₂⁺", "Hydrogen ion"],
};
const canvas = byId("geometry-canvas");
const chooseFile = byId("choose-file");
const fileInput = byId("molecular-file");
const dropzone = byId("dropzone");
const experimentForm = byId("experiment-form");
const runButton = byId("run-experiment");
const MAX_FILE_BYTES = 64 * 1024;
const HISTORY_KEY = "quantein.runs.v1";
let presets = [];
let molecule = null;
let xyz = null;
let uploadVersion = 0;
let running = false;
let cloudProviders = [];
let canPreviewCloud = false;
let cloudServerAvailable = false;
let hosted = false;
let history = readHistory();
let selectedRun = history[0]?.id;

function readHistory() {
  try {
    const saved = JSON.parse(localStorage.getItem(HISTORY_KEY));
    return Array.isArray(saved) ? saved.filter((run) => run?.id && run.report?.simulators) : [];
  } catch {
    return [];
  }
}

function showPage(moveFocus = false) {
  if (location.hash === "#main") return;
  const hash = location.hash.slice(1);
  const current = pages.includes(hash) ? hash : "molecules";
  for (const page of pages) {
    byId(page).hidden = page !== current;
    const link = document.querySelector(`nav a[href="#${page}"]`);
    if (page === current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (current === "results") renderResults();
  if (moveFocus) {
    byId(`${current}-title`).focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

function message(id, text, isError = false) {
  const element = byId(id);
  element.hidden = !text;
  element.textContent = text;
  element.toggleAttribute("data-error", isError);
}

async function request(path, payload) {
  const response = await fetch(path, payload === undefined ? undefined : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) {
    throw new Error(data?.error || `The server could not complete the request (${response.status}).`);
  }
  return data;
}

function moleculeLabel(item) {
  return presetLabels[item.preset]?.[1] ?? item.name;
}

function selectMolecule(next, file = null) {
  molecule = next;
  xyz = file;
  const detail = describeGeometry(next);
  const name = moleculeLabel(next);
  byId("geometry-name").textContent = name;
  byId("geometry-detail").textContent = detail;
  byId("geometry-unit").textContent = next.unit === "bohr" ? "Bohr" : "Ångströms";
  byId("geometry-empty").hidden = true;
  byId("configure").hidden = false;
  canvas.setAttribute("aria-label", `${name} geometry, ${detail}`);
  drawGeometry(canvas, next);

  byId("experiment-molecule").textContent = name;
  byId("experiment-molecule-detail").textContent = detail;
  for (const key of ["basis", "charge", "multiplicity"]) byId(key).value = next[key];
  for (const key of ["electrons", "orbitals"]) byId(key).value = "";
  for (const button of document.querySelectorAll(".preset")) {
    button.setAttribute("aria-pressed", String(button.dataset.preset === next.preset));
  }
  runButton.disabled = running;
  if (!running) message("run-message", "");
}

function renderPresets() {
  byId("preset-count").textContent = `${presets.length} available`;
  byId("preset-list").replaceChildren(...presets.map((preset) => {
    const button = document.createElement("button");
    const [formula, name] = presetLabels[preset.name] || [preset.atoms[0][0], preset.name];
    button.type = "button";
    button.className = "preset";
    button.dataset.preset = preset.preset;
    button.setAttribute("aria-pressed", "false");
    button.innerHTML = `<span class="preset-symbol">${escape(formula)}</span>
      <span><span class="preset-name">${escape(name)}</span><span class="preset-basis">${escape(preset.basis)}</span></span>
      <span class="preset-arrow" aria-hidden="true">↗</span>`;
    button.addEventListener("click", () => {
      uploadVersion++;
      message("upload-message", "");
      selectMolecule(preset);
    });
    return button;
  }));
}

async function upload(file) {
  const version = ++uploadVersion;
  if (!file) return;
  if (!file.name.toLowerCase().endsWith(".xyz") || file.size > MAX_FILE_BYTES) {
    message("upload-message", "Choose an XYZ file up to 64 KB.", true);
    return;
  }
  message("upload-message", "Reading geometry…");
  try {
    const input = { filename: file.name, content: await file.text() };
    const preview = await request("/api/preview", { xyz: input });
    if (version !== uploadVersion) return;
    selectMolecule(preview, input);
    message("upload-message", `Loaded ${file.name}`);
  } catch (error) {
    if (version === uploadVersion) message("upload-message", error.message, true);
  }
}

function getExperiment() {
  const form = new FormData(experimentForm);
  const simulators = form.getAll("backend");
  if (!simulators.length) throw new Error("Select at least one simulator.");

  const electrons = byId("electrons").valueAsNumber;
  const orbitals = byId("orbitals").valueAsNumber;
  let activeSpace = null;
  if (!Number.isNaN(electrons) || !Number.isNaN(orbitals)) {
    if (!Number.isInteger(electrons) || !Number.isInteger(orbitals)) {
      throw new Error("Enter both the active electrons and spatial orbitals.");
    }
    if (electrons > 2 * orbitals) throw new Error("Active electrons must fit into the selected orbitals.");
    activeSpace = { electrons, orbitals };
  }

  const basis = byId("basis").value.trim();
  if (!basis) throw new Error("Enter a basis set.");
  const provider = byId("cloud-provider").value;
  let hardware = null;
  if (provider) {
    if (!cloudServerAvailable) throw new Error("Restart the workspace server to load cloud support.");
    if (!canPreviewCloud) throw new Error("Install the qiskit extra to prepare cloud measurements.");
    const device = byId("cloud-device").value.trim();
    if (!device) throw new Error("Enter a device name or ARN.");
    hardware = { provider, device, shots: byId("cloud-shots").valueAsNumber, submit: byId("cloud-mode").value === "submit" };
  }
  return {
    ...(xyz ? { xyz } : { preset: molecule.preset }),
    settings: { basis, charge: byId("charge").valueAsNumber, multiplicity: byId("multiplicity").valueAsNumber },
    backends: simulators,
    active_space: activeSpace,
    classical: byId("classical").value,
    hardware,
  };
}

function updateCloudControls() {
  const provider = byId("cloud-provider").value;
  const fields = byId("cloud-config");
  const mode = byId("cloud-mode");
  const canSubmit = canPreviewCloud && cloudProviders.includes(provider);
  fields.hidden = fields.disabled = !provider;
  mode.querySelector('option[value="submit"]').disabled = !canSubmit;
  if (!canSubmit) mode.value = "preview";
  byId("run-label").textContent = !provider ? "Run experiment" : mode.value === "submit" ? "Submit cloud run" : "Preview cloud run";
  let help = "Preview estimates the measurement workload using a simulator.";
  if (!cloudServerAvailable) help = "Restart the workspace server to load cloud support.";
  else if (!canPreviewCloud) help = "Install the qiskit extra to preview measurement circuits.";
  else if (hosted) help = "Preview measurements here. Submit jobs from your private Quantein runner.";
  else if (!canSubmit) help = `Install the ${provider} extra to submit jobs.`;
  else if (mode.value === "submit") help = "The provider may charge for circuits and shots.";
  byId("cloud-help").textContent = help;
}

async function runExperiment(event) {
  event.preventDefault();
  if (!molecule || running) return;
  let params;
  try {
    params = getExperiment();
  } catch (error) {
    message("run-message", error.message, true);
    return;
  }

  const name = moleculeLabel(molecule);
  running = true;
  runButton.disabled = true;
  message("run-message", params.hardware?.submit ? "Running benchmark and waiting for provider results…" : "Running benchmark…");
  try {
    const report = await request("/api/benchmark", params);
    const id = crypto.randomUUID();
    history.unshift({ id, name, time: new Date().toISOString(), params, report });
    history = history.slice(0, 20);
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify(history));
    } catch {
      // The current session can still render and export results.
    }
    selectedRun = id;
    message("run-message", "");
    if (location.hash === "#results") renderResults();
    else location.hash = "results";
  } catch (error) {
    message("run-message", error.message, true);
  } finally {
    if (params.hardware?.submit) {
      byId("cloud-mode").value = "preview";
      updateCloudControls();
    }
    running = false;
    runButton.disabled = false;
  }
}

function escape(value) {
  const characters = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  return String(value ?? "").replace(/[&<>"']/g, (character) => characters[character]);
}

function energy(value) {
  return typeof value === "number" ? value.toFixed(8) : "—";
}

function millihartreeError(value) {
  if (typeof value !== "number") return "—";
  const millihartree = 1000 * value;
  return millihartree > 0 && millihartree < 1e-6 ? millihartree.toExponential(2) : millihartree.toFixed(6);
}

function renderInterpretation(analysis) {
  if (!analysis) return "";
  const paragraphs = [...analysis.summary, ...analysis.simulators.map(({ explanation }) => explanation)];
  return `<section class="result-interpretation" aria-labelledby="interpretation-title">
    <h3 id="interpretation-title">What this run tells you</h3>
    ${paragraphs.map((paragraph) => `<p>${escape(paragraph)}</p>`).join("")}
  </section>`;
}

function renderHardware(hardware) {
  if (!hardware) return "";
  return `<section class="result-description cloud-result" aria-label="Cloud measurement">
    <h3>${escape(providers[hardware.provider])} · ${escape(hardware.device)}</h3>
    <p>${escape(hardware.measurement_circuits)} measurement circuits · ${escape(hardware.shots_per_circuit)} shots per circuit</p>
    ${hardware.status === "preview" ? "<p>Preview only</p>" : `<p>Measured energy (Eₕ) ${energy(hardware.energy_hartree)} ± ${energy(hardware.standard_error_hartree)}</p>
      <p>Difference from simulation (Eₕ) ${energy(hardware.delta_vs_simulation_hartree)} · Difference from FCI (Eₕ) ${energy(hardware.delta_vs_fci_hartree)}</p>`}
  </section>`;
}

function renderResults() {
  const content = byId("results-content");
  const run = history.find(({ id }) => id === selectedRun);
  if (!run) {
    content.innerHTML = `<section class="panel empty"><h2>No results yet</h2>
      <p>Run an experiment to compare simulator and reference energies.</p>
      <a class="button button-primary" href="#experiments">Configure experiment <span aria-hidden="true">↗</span></a></section>`;
    return;
  }

  const report = run.report;
  const analysis = interpretResult(report.raw);
  const simulatorAnalysis = new Map(analysis?.simulators.map((row) => [row.backend, row]));
  content.innerHTML = `<section class="panel" aria-labelledby="run-title">
    <div class="panel-header results-head">
      <h2 id="run-title">${escape(run.name)} · ${escape(run.params.settings.basis.toUpperCase())}</h2>
      <div class="result-actions">
        <label for="run-history" class="sr-only">Run history</label>
        <select id="run-history">${history.map(({ id, name, time }) =>
          `<option value="${escape(id)}" ${id === selectedRun ? "selected" : ""}>${escape(name)} · ${escape(new Date(time).toLocaleString())}</option>`).join("")}</select>
        <button type="button" class="button button-secondary" id="download-run">Export JSON <span aria-hidden="true">↓</span></button>
      </div>
    </div>
    <dl class="metrics">
      <div class="metric"><dt>Exact reference (Eₕ)</dt><dd>${energy(report.reference_energy)}</dd></div>
      <div class="metric"><dt>Hartree–Fock (Eₕ)</dt><dd>${energy(report.hf_energy)}</dd></div>
      <div class="metric"><dt>Correlation lowering (Eₕ)</dt><dd>${energy(analysis?.hartree_fock_to_fci_lowering_hartree)}</dd></div>
    </dl>
    ${report.source ? `<p class="result-description">${escape(report.qubits)} simulated qubits · Integrals ${escape(report.source)} · Exact solver ${run.params.classical === "cuda" ? "NVIDIA CUDA" : "CPU"}</p>` : ""}
    <div class="table-scroll" tabindex="0" role="region" aria-label="Simulator results">
      <table>
        <thead><tr><th scope="col">Simulator</th><th scope="col">Energy (Eₕ)</th><th scope="col">Absolute error (mEₕ)</th><th scope="col">Correlation recovered</th><th scope="col">Energy evaluations</th><th scope="col">Status</th></tr></thead>
        <tbody>${report.simulators.map((row) => {
          const metrics = simulatorAnalysis.get(row.backend);
          const recovery = metrics?.correlation_recovered_percent;
          return `<tr>
          <th scope="row">${escape(backends[row.backend] || row.backend)}</th>
          <td>${energy(row.energy)}</td>
          <td>${millihartreeError(row.error_hartree)}</td>
          <td>${typeof recovery === "number" ? `${recovery.toFixed(2)}%` : "—"}</td>
          <td>${escape(metrics?.energy_evaluations ?? "—")}</td>
          <td${row.message ? ' class="table-error"' : ""} title="${escape(row.message)}">${escape(row.status)}</td>
        </tr>`;
        }).join("")}</tbody>
      </table>
    </div>
    ${renderInterpretation(analysis)}
    ${renderHardware(report.raw?.hardware)}
  </section>`;

  byId("run-history").addEventListener("change", (event) => {
    selectedRun = event.target.value;
    renderResults();
    byId("run-history").focus();
  });
  byId("download-run").addEventListener("click", () => {
    const payload = { molecule: run.name, time: run.time, experiment: run.params, result: report.raw, analysis };
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2) + "\n"], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `quantein-${run.id.slice(0, 8)}.json`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
}

window.addEventListener("hashchange", () => showPage(true));
new ResizeObserver(() => drawGeometry(canvas, molecule)).observe(canvas);
chooseFile.addEventListener("click", () => fileInput.click());
fileInput.addEventListener("change", () => {
  upload(fileInput.files[0]);
  fileInput.value = "";
});
dropzone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropzone.classList.add("is-dragging");
});
dropzone.addEventListener("dragleave", (event) => {
  if (!dropzone.contains(event.relatedTarget)) dropzone.classList.remove("is-dragging");
});
dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("is-dragging");
  upload(event.dataTransfer.files[0]);
});
experimentForm.addEventListener("submit", runExperiment);
byId("cloud-provider").addEventListener("change", () => {
  byId("cloud-device").value = "";
  byId("cloud-mode").value = "preview";
  updateCloudControls();
});
byId("cloud-mode").addEventListener("change", updateCloudControls);

showPage();
byId("configure").hidden = true;
byId("geometry-empty").hidden = false;
runButton.disabled = true;

try {
  const workspace = await request("/api/workspace");
  hosted = workspace.environment === "vercel";
  byId("workspace-environment").textContent = hosted ? "Vercel workspace" : "Local workspace";
  cloudServerAvailable = Array.isArray(workspace.cloud_providers);
  cloudProviders = workspace.cloud_providers ?? [];
  canPreviewCloud = workspace.backends.includes("qiskit");
  const gpuOption = byId("classical-cuda");
  gpuOption.disabled = !workspace.cuda_classical;
  if (gpuOption.disabled) gpuOption.textContent = hosted ? "NVIDIA CUDA GPU · Private runner" : "NVIDIA CUDA GPU · Requires CuPy";
  updateCloudControls();
  presets = workspace.presets;
  renderPresets();
  if (presets.length && !molecule) selectMolecule(presets[0]);
  for (const label of document.querySelectorAll("[data-package]")) {
    const installed = workspace.backends.includes(label.dataset.package);
    label.textContent = installed ? "Installed" : "Requires extra";
    label.closest("label").querySelector("input").disabled = !installed;
  }
} catch (error) {
  byId("preset-list").innerHTML = `<p class="empty" role="status">${escape(error.message)}</p>`;
}
