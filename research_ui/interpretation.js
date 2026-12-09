const ENERGY_TOLERANCE = 1e-7;
const simulatorNames = { numpy: "NumPy", pennylane: "PennyLane", qiskit: "Qiskit", cudaq: "CUDA-Q" };

const hartree = (value) => `${value.toFixed(8)} Hartree`;

export function interpretResult(result) {
  const hf = result?.results?.find(({ method }) => method === "RHF" || method === "ROHF");
  const fci = result?.results?.find(({ method }) => method === "FCI");
  if (!Number.isFinite(hf?.energy_hartree) || !Number.isFinite(fci?.energy_hartree)) return null;

  const gap = hf.energy_hartree - fci.energy_hartree;
  const measurableGap = gap > ENERGY_TOLERANCE;
  const { molecule, active_particles: particles, bond_stretch: stretch, hardware } = result;
  const electrons = particles?.reduce((sum, count) => sum + count, 0);
  const model = [
    molecule?.basis?.toUpperCase(),
    electrons ? `${electrons} active ${electrons === 1 ? "electron" : "electrons"}` : null,
    result.active_orbitals ? `${result.active_orbitals} spatial ${result.active_orbitals === 1 ? "orbital" : "orbitals"}` : null,
  ].filter(Boolean);
  if (molecule?.atoms?.length === 2) {
    const [, x, y, z] = molecule.atoms[0];
    const [, otherX, otherY, otherZ] = molecule.atoms[1];
    const distance = Number(Math.hypot(x - otherX, y - otherY, z - otherZ).toFixed(4));
    model.push(`${distance} ${molecule.unit === "bohr" ? "bohr" : "Å"} between the nuclei`);
  }
  const details = model.length ? ` (${model.join(", ")})` : "";
  const summary = [`The classical FCI calculation found a total ground-state energy of ${hartree(fci.energy_hartree)} for this geometry${details}. That reference is exact within the orbital space used in this run.`];
  if (measurableGap) {
    summary.push(`Letting the electrons respond to each other beyond Hartree–Fock lowered the calculated energy by ${hartree(gap)}. This lowering is the size of the correlation energy.`);
  } else {
    summary.push("Hartree–Fock and FCI agree within numerical tolerance for this model. A correlation recovery percentage would be unstable at this gap size.");
  }

  const simulators = result.results.filter(({ method }) => method === "VQE").map((row) => {
    const recovered = hf.energy_hartree - row.energy_hartree;
    const residual = row.energy_hartree - fci.energy_hartree;
    const percent = measurableGap ? 100 * recovered / gap : null;
    const name = simulatorNames[row.backend] ?? row.backend;
    const difference = Math.abs(residual) <= ENERGY_TOLERANCE
      ? "matched the FCI reference within numerical tolerance"
      : `landed ${hartree(Math.abs(residual))} ${residual > 0 ? "above" : "below"} the FCI reference`;
    let explanation = `The ${name} simulation ${difference}.`;
    if (percent !== null) explanation += ` It recovered ${percent.toFixed(2)}% of the Hartree–Fock-to-FCI energy lowering.`;
    if (!row.converged) explanation += " The optimizer stopped before meeting its convergence target.";
    return {
      backend: row.backend,
      energy_lowering_vs_hf_hartree: recovered,
      absolute_error_vs_fci_hartree: Math.abs(residual),
      correlation_recovered_percent: percent,
      energy_evaluations: row.evaluations,
      elapsed_seconds: row.elapsed_seconds,
      explanation,
    };
  });

  if (stretch) {
    summary.push(`Stretching H₂ from ${stretch.shorter_distance_bohr.toFixed(1)} to ${stretch.longer_distance_bohr.toFixed(1)} bohr raised the FCI energy by ${hartree(stretch.energy_increase_hartree)}. The gap between Hartree–Fock and FCI grew from ${hartree(stretch.shorter_hf_gap_hartree)} to ${hartree(stretch.longer_hf_gap_hartree)}. Electron correlation mattered more at the longer distance in this model.`);
  }

  if (hardware?.status === "preview") {
    const totalShots = hardware.measurement_circuits * hardware.shots_per_circuit;
    summary.push(`The cloud preview estimated ${totalShots.toLocaleString("en-US")} shots across ${hardware.measurement_circuits} measurement circuits. The reported energy came from the simulator.`);
  } else if (hardware?.status === "completed") {
    summary.push(`The provider's measured energy was ${hartree(hardware.energy_hartree)} with a sampling standard error of ${hartree(hardware.standard_error_hartree)}.`);
  }

  return {
    correlation_energy_hartree: -gap,
    hartree_fock_to_fci_lowering_hartree: gap,
    simulators,
    summary,
  };
}
