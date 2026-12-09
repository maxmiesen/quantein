import assert from "node:assert/strict";
import test from "node:test";
import { interpretResult } from "../research_ui/interpretation.js";


test("historical H2 exports explain the energy gap and planned measurements", () => {
  const result = {
    molecule: { basis: "sto-3g", atoms: [["H", 0, 0, 0], ["H", 0, 0, 1.4]], unit: "bohr" },
    active_particles: [1, 1],
    active_orbitals: 2,
    results: [
      { method: "RHF", energy_hartree: -1.1167143250625706 },
      { method: "FCI", energy_hartree: -1.1372759436170654 },
      { method: "VQE", backend: "qiskit", energy_hartree: -1.1372759436170563, converged: true, evaluations: 36 },
    ],
    hardware: { status: "preview", measurement_circuits: 5, shots_per_circuit: 1024 },
  };
  const analysis = interpretResult(result);
  assert.ok(Math.abs(analysis.correlation_energy_hartree + 0.02056161855) < 1e-10);
  assert.ok(Math.abs(analysis.simulators[0].correlation_recovered_percent - 100) < 1e-9);
  assert.ok(analysis.simulators[0].absolute_error_vs_fci_hartree > 0);
  assert.match(analysis.simulators[0].explanation, /matched the FCI reference/);
  assert.match(analysis.summary.join(" "), /1.4 bohr.*0.02056162 Hartree.*5,120 shots/);
});

test("one-electron models omit a recovery percentage when the gap vanishes", () => {
  const energy = -0.5826953681;
  const analysis = interpretResult({ results: [
    { method: "ROHF", energy_hartree: energy },
    { method: "FCI", energy_hartree: energy },
    { method: "VQE", backend: "numpy", energy_hartree: energy, converged: true },
  ] });
  assert.equal(analysis.simulators[0].correlation_recovered_percent, null);
  assert.match(analysis.summary[1], /agree within numerical tolerance/);
});

test("a partially optimized result distinguishes recovery from convergence", () => {
  const analysis = interpretResult({ results: [
    { method: "RHF", energy_hartree: -1 },
    { method: "FCI", energy_hartree: -1.25 },
    { method: "VQE", backend: "numpy", energy_hartree: -1.125, converged: false },
  ] });
  const row = analysis.simulators[0];
  assert.equal(row.correlation_recovered_percent, 50);
  assert.equal(row.absolute_error_vs_fci_hartree, 0.125);
  assert.match(row.explanation, /above the FCI reference/);
  assert.match(row.explanation, /stopped before meeting its convergence target/);
});
