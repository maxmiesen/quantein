from collections.abc import Callable, Sequence
from dataclasses import dataclass
from math import dist, isclose, isfinite
from time import perf_counter

import numpy as np
from scipy.linalg import eigvalsh
from scipy.optimize import minimize

from .cloud import HardwareConfig, HardwareResult, measure_on_hardware
from .electronic_structure import ActiveSpace, prepare_electronic_structure
from .hamiltonian import determinant_indices, determinant_matrix, excitations, fermionic_hamiltonian, reference_occupation
from .molecules import PRESETS, Molecule
from .simulators import BACKENDS, external_objective, numpy_objective


@dataclass(frozen=True)
class EnergyResult:
    method: str
    backend: str
    energy_hartree: float
    error_vs_fci_hartree: float
    elapsed_seconds: float | None = None
    converged: bool = True
    evaluations: int | None = None
    parameters: tuple[float, ...] | None = None
    optimizer_message: str | None = None


@dataclass(frozen=True)
class BondStretchBenchmark:
    shorter_distance_bohr: float
    longer_distance_bohr: float
    shorter_fci_hartree: float
    longer_fci_hartree: float
    energy_increase_hartree: float
    shorter_hf_gap_hartree: float
    longer_hf_gap_hartree: float


@dataclass(frozen=True)
class BenchmarkResult:
    molecule: Molecule
    integral_source: str
    active_orbitals: int
    active_particles: tuple[int, int]
    frozen_orbitals: int
    qubits: int
    determinants: int
    energy_offset_hartree: float
    preparation_seconds: float
    max_iterations: int
    results: tuple[EnergyResult, ...]
    hardware: HardwareResult | None = None
    bond_stretch: BondStretchBenchmark | None = None


def run_benchmark(
    molecule: Molecule,
    *,
    active_space: ActiveSpace | None = None,
    backends: Sequence[str] = ("numpy",),
    source: str = "auto",
    classical: str = "cpu",
    max_iterations: int = 200,
    hardware: HardwareConfig | None = None,
    on_submit: Callable[[str], None] | None = None,
) -> BenchmarkResult:
    """Compare total energies for one geometry, basis, active space, and spin projection."""
    if not backends or any(backend not in BACKENDS for backend in backends):
        raise ValueError(f"Choose at least one simulator from {', '.join(BACKENDS)}.")
    if max_iterations < 1:
        raise ValueError("The VQE iteration limit must be positive.")
    if classical not in {"cpu", "cuda"}:
        raise ValueError("The classical solver must use cpu or cuda.")

    start = perf_counter()
    structure = prepare_electronic_structure(molecule, active_space, source)
    qubits = 2 * structure.orbitals
    terms = fermionic_hamiltonian(structure)
    occupied = reference_occupation(structure.orbitals, structure.particles)
    states = determinant_indices(structure.orbitals, structure.particles)
    preparation_seconds = perf_counter() - start

    start = perf_counter()
    matrix = determinant_matrix(terms, states, qubits)
    exact_energy = _lowest_eigenvalue(matrix, classical)
    fci_time = perf_counter() - start
    if not isfinite(exact_energy) or exact_energy > structure.hf_energy + 1e-7:
        raise RuntimeError("The classical reference disagrees with the Hartree–Fock energy.")
    results = [
        EnergyResult(structure.hf_method, structure.source, structure.hf_energy, structure.hf_energy - exact_energy),
        EnergyResult("FCI", classical, exact_energy, 0.0, fci_time),
    ]

    generators = excitations(structure.orbitals, structure.particles)
    initial = np.zeros(len(generators))
    for backend in dict.fromkeys(backends):
        start = perf_counter()
        if backend == "numpy":
            objective = numpy_objective(matrix, states, occupied, generators, qubits)
        else:
            objective = external_objective(backend, terms, occupied, generators, qubits)
        initial_energy = float(objective(initial))
        if not isclose(initial_energy, structure.hf_energy, abs_tol=1e-7, rel_tol=0):
            raise RuntimeError(f"{backend} and the classical reference disagree on the starting energy.")

        if len(generators):
            optimum = minimize(
                objective, initial, jac="3-point", method="BFGS",
                options={"maxiter": max_iterations, "gtol": 1e-7},
            )
            energy = float(optimum.fun)
            parameters = tuple(map(float, optimum.x))
            converged, evaluations, message = bool(optimum.success), int(optimum.nfev) + 1, str(optimum.message)
        else:
            energy, parameters = initial_energy, ()
            converged, evaluations, message = True, 1, "No spin-preserving excitations."
        if not isfinite(energy) or energy < exact_energy - 1e-7:
            raise RuntimeError(f"{backend} returned an invalid variational energy.")
        results.append(EnergyResult(
            "VQE", backend, energy, energy - exact_energy, perf_counter() - start,
            converged, evaluations, parameters, message,
        ))

    measured = None
    if hardware is not None:
        best = min(results[2:], key=lambda result: result.energy_hartree)
        measured = measure_on_hardware(
            hardware, terms, occupied, generators, qubits, best.parameters or (),
            best.backend, best.energy_hartree, exact_energy, on_submit,
        )
    bond_stretch = None
    if structure.source == "bundled-sto3g" and molecule in (PRESETS["h2"], PRESETS["h2-stretched"]):
        bond_stretch = _benchmark_hydrogen_stretch(molecule, exact_energy, structure.hf_energy)
    return BenchmarkResult(
        molecule, structure.source, structure.orbitals, structure.particles,
        structure.frozen_orbitals, qubits, len(states), structure.offset,
        preparation_seconds, max_iterations, tuple(results), measured, bond_stretch,
    )


def _benchmark_hydrogen_stretch(molecule: Molecule, exact: float, hf: float) -> BondStretchBenchmark:
    short, long = PRESETS["h2"], PRESETS["h2-stretched"]
    other = long if molecule == short else short
    structure = prepare_electronic_structure(other, None, "auto")
    states = determinant_indices(structure.orbitals, structure.particles)
    matrix = determinant_matrix(fermionic_hamiltonian(structure), states, 2 * structure.orbitals)
    energies = {molecule.name: (exact, hf - exact)}
    reference = _lowest_eigenvalue(matrix, "cpu")
    energies[other.name] = (reference, structure.hf_energy - reference)
    short_exact, short_gap = energies[short.name]
    long_exact, long_gap = energies[long.name]
    return BondStretchBenchmark(
        dist(short.atoms[0][1:], short.atoms[1][1:]), dist(long.atoms[0][1:], long.atoms[1][1:]),
        short_exact, long_exact, long_exact - short_exact, short_gap, long_gap,
    )


def _lowest_eigenvalue(matrix: np.ndarray, classical: str) -> float:
    if classical == "cpu":
        return float(eigvalsh(matrix, subset_by_index=(0, 0))[0])
    try:
        import cupy as cp
    except ImportError as error:
        raise RuntimeError("Install CuPy on a CUDA host to use the GPU classical solver.") from error
    with cp.errstate(linalg="raise"):
        return float(cp.linalg.eigvalsh(cp.asarray(matrix))[0].item())
