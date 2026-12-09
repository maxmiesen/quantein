import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from math import isclose, sqrt
from time import perf_counter

from .hamiltonian import Monomial, Terms
from .simulators import qiskit_problem


PROVIDERS = ("ibm", "braket", "azure")
CountResult = Mapping[str, int]


@dataclass(frozen=True)
class HardwareConfig:
    provider: str
    device: str
    shots: int = 1024
    submit: bool = False

    def __post_init__(self) -> None:
        if self.provider not in PROVIDERS or not self.device.strip():
            raise ValueError("Choose a supported provider and a device name or ARN.")
        if self.shots < 2:
            raise ValueError("Hardware measurement requires at least two shots per circuit.")


@dataclass(frozen=True)
class HardwareResult:
    provider: str
    device: str
    shots_per_circuit: int
    measurement_circuits: int
    simulated_backend: str
    simulated_energy_hartree: float
    status: str = "preview"
    energy_hartree: float | None = None
    standard_error_hartree: float | None = None
    delta_vs_simulation_hartree: float | None = None
    delta_vs_fci_hartree: float | None = None
    observed_shots: tuple[int, ...] = ()
    job_ids: tuple[str, ...] = ()
    elapsed_seconds: float | None = None


def measure_on_hardware(
    config: HardwareConfig, terms: Terms, occupied: tuple[int, ...], excitations: tuple[Monomial, ...],
    qubits: int, values: tuple[float, ...], simulated_backend: str, simulated_energy: float,
    exact_energy: float, on_submit: Callable[[str], None] | None,
) -> HardwareResult:
    try:
        from qiskit.quantum_info import Statevector

        circuit, parameters, observable = qiskit_problem(terms, occupied, excitations, qubits)
        circuit = circuit.assign_parameters(dict(zip(parameters, values, strict=True)))
        circuit_energy = Statevector.from_instruction(circuit).expectation_value(observable).real
        if not isclose(circuit_energy, simulated_energy, abs_tol=1e-7, rel_tol=0):
            raise RuntimeError("The cloud circuit does not reproduce the optimized local energy.")
        offset, measurement_terms, circuits = measurement_plan(circuit, observable)
    except ImportError as error:
        raise RuntimeError("Install Quantein with the qiskit extra to prepare cloud circuits.") from error

    common = dict(
        provider=config.provider, device=config.device, shots_per_circuit=config.shots,
        measurement_circuits=len(circuits), simulated_backend=simulated_backend,
        simulated_energy_hartree=simulated_energy,
    )
    if not config.submit:
        return HardwareResult(**common)

    start = perf_counter()
    counts, job_ids = _submit(config, circuits, on_submit) if circuits else ([], ())
    groups = [
        group_statistics(group, histogram)
        for group, histogram in zip(measurement_terms, counts, strict=True)
    ]
    energy = offset + sum(mean for mean, _, _ in groups)
    return HardwareResult(
        **common, status="completed", energy_hartree=energy,
        standard_error_hartree=sqrt(sum(variance for _, variance, _ in groups)),
        delta_vs_simulation_hartree=energy - simulated_energy, delta_vs_fci_hartree=energy - exact_energy,
        observed_shots=tuple(shots for _, _, shots in groups), job_ids=job_ids,
        elapsed_seconds=perf_counter() - start,
    )


def measurement_plan(circuit, observable):
    """Group qubit-wise commuting Pauli terms and bind one readout circuit per group."""
    from qiskit.quantum_info import SparsePauliOp

    terms = observable.simplify(atol=1e-12, rtol=0).to_list()
    identity = "I" * circuit.num_qubits
    offset = sum(coefficient.real for word, coefficient in terms if word == identity)
    sampled = [(word, coefficient) for word, coefficient in terms if word != identity]
    if not sampled:
        return float(offset), [], []

    measurement_terms, circuits = [], []
    for group in SparsePauliOp.from_list(sampled).group_commuting(qubit_wise=True):
        measurement = circuit.copy(name=f"quantein_group_{len(circuits)}")
        bases = ["I"] * circuit.num_qubits
        parity_terms = []
        for word, coefficient in group.to_list():
            mask = 0
            for qubit, letter in enumerate(reversed(word)):
                if letter != "I":
                    bases[qubit] = letter
                    mask |= 1 << qubit
            parity_terms.append((mask, float(coefficient.real)))
        for qubit, basis in enumerate(bases):
            if basis == "Y":
                measurement.sdg(qubit)
            if basis in {"X", "Y"}:
                measurement.h(qubit)
        measurement.measure_all()
        measurement_terms.append(parity_terms)
        circuits.append(measurement)
    return float(offset), measurement_terms, circuits


def group_statistics(terms: list[tuple[int, float]], counts: CountResult) -> tuple[float, float, int]:
    """Estimate mean and variance of the mean, retaining covariance within a group."""
    shots = sum(counts.values())
    if shots < 2:
        raise RuntimeError("A provider returned fewer than two usable shots for a measurement circuit.")
    weighted_outcomes = []
    for label, count in counts.items():
        bits = int(label.replace(" ", ""), 2)
        value = sum(coefficient * (-1 if (bits & mask).bit_count() % 2 else 1) for mask, coefficient in terms)
        weighted_outcomes.append((value, count))
    mean = sum(value * count for value, count in weighted_outcomes) / shots
    variance = sum(count * (value - mean) ** 2 for value, count in weighted_outcomes) / (shots * (shots - 1))
    return mean, variance, shots


def _submit(config: HardwareConfig, circuits, on_submit: Callable[[str], None] | None):
    job_ids = []

    def register(job) -> None:
        identifier = job.job_id()
        job_ids.append(identifier)
        if on_submit is not None:
            on_submit(identifier)

    try:
        if config.provider == "ibm":
            from qiskit.transpiler import generate_preset_pass_manager
            from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2

            backend = QiskitRuntimeService().backend(config.device)
            manager = generate_preset_pass_manager(backend=backend, optimization_level=1)
            compiled = manager.run(circuits)
            job = SamplerV2(mode=backend).run(compiled, shots=config.shots)
            register(job)
            counts = [pub.data.meas.get_counts() for pub in job.result()]
        elif config.provider == "braket":
            from qiskit_braket_provider import BraketAwsBackend

            if config.device.startswith("arn:"):
                backend = BraketAwsBackend(arn=config.device)
            else:
                from qiskit_braket_provider import BraketProvider

                backend = BraketProvider().get_backend(config.device)
            job = backend.run(circuits, shots=config.shots)
            register(job)
            result = job.result()
            counts = [result.get_counts(index) for index in range(len(circuits))]
        else:
            from qiskit import transpile
            from qdk.azure import Workspace
            from qdk.azure.qiskit import AzureQuantumProvider

            resource_id = os.environ.get("AZURE_QUANTUM_RESOURCE_ID")
            if not resource_id:
                raise RuntimeError("Set AZURE_QUANTUM_RESOURCE_ID to your Azure Quantum workspace resource ID.")
            workspace = Workspace(resource_id=resource_id)
            backend = AzureQuantumProvider(workspace).get_backend(config.device)
            compiled = transpile(circuits, basis_gates=["x", "h", "s", "sdg", "rx", "ry", "rz", "cx"], optimization_level=0)
            jobs = []
            for circuit in compiled:
                job = backend.run(circuit, shots=config.shots)
                register(job)
                jobs.append(job)
            counts = [job.result().get_counts() for job in jobs]
    except ImportError as error:
        raise RuntimeError(f"Install Quantein with the {config.provider} extra to submit cloud jobs: {error}") from error
    except Exception as error:
        if job_ids:
            raise RuntimeError(f"{config.provider} job processing failed. Submitted job IDs: {', '.join(job_ids)}. {error}") from error
        raise RuntimeError(f"{config.provider} could not submit these circuits: {error}") from error
    return counts, tuple(job_ids)
