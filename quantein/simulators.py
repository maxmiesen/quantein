from collections.abc import Callable
from math import cos, sin

import numpy as np

from .hamiltonian import Monomial, Terms, excitation_generator, ladder_action


BACKENDS = ("numpy", "pennylane", "qiskit", "cudaq")
Objective = Callable[[np.ndarray], float]


def numpy_objective(
    matrix: np.ndarray, states: np.ndarray, occupied: tuple[int, ...],
    excitations: tuple[Monomial, ...], qubits: int,
) -> Objective:
    initial = sum(1 << index for index in occupied)
    rotations = [ladder_action(term, states) for term in excitations]

    def energy(parameters: np.ndarray) -> float:
        state = np.zeros(1 << qubits)
        state[initial] = 1.0
        for angle, (source, target, signs) in zip(parameters, rotations, strict=True):
            # Exp(theta * (T - T†)) rotates disjoint pairs of determinants.
            left, right = state[source], state[target]
            cosine, sine = cos(angle), sin(angle) * signs
            state[source] = cosine * left - sine * right
            state[target] = sine * left + cosine * right
        sector_state = state[states]
        return float(sector_state @ (matrix @ sector_state))

    return energy


def external_objective(
    backend: str, terms: Terms, occupied: tuple[int, ...],
    excitations: tuple[Monomial, ...], qubits: int,
) -> Objective:
    try:
        if backend == "qiskit":
            return _qiskit_objective(terms, occupied, excitations, qubits)
        observable = _openfermion_words(terms, qubits)
        rotations = [_openfermion_words(excitation_generator(term), qubits) for term in excitations]
        if backend == "pennylane":
            return _pennylane_objective(observable, rotations, occupied, qubits)
        return _cudaq_objective(observable, rotations, occupied, qubits)
    except ImportError as error:
        raise RuntimeError(f"Install Quantein with the {backend} extra to use this simulator: {error}") from error


def _openfermion_words(terms: Terms, qubits: int) -> list[tuple[str, float]]:
    from openfermion import FermionOperator, jordan_wigner

    operator = FermionOperator()
    for monomial, coefficient in terms.items():
        operator += FermionOperator(tuple((index, int(creation)) for index, creation in monomial), coefficient)

    words = []
    for paulis, coefficient in jordan_wigner(operator).terms.items():
        word = ["I"] * qubits
        for index, letter in paulis:
            word[index] = letter
        words.append(("".join(word), float(coefficient.real)))
    return words


def _qiskit_objective(
    terms: Terms, occupied: tuple[int, ...], excitations: tuple[Monomial, ...], qubits: int,
) -> Objective:
    from qiskit.quantum_info import Statevector

    circuit, parameters, observable = qiskit_problem(terms, occupied, excitations, qubits)

    def energy(values: np.ndarray) -> float:
        bound = circuit.assign_parameters(dict(zip(parameters, values, strict=True)))
        return float(Statevector.from_instruction(bound).expectation_value(observable).real)

    return energy


def qiskit_problem(terms: Terms, occupied: tuple[int, ...], excitations: tuple[Monomial, ...], qubits: int):
    from qiskit import QuantumCircuit
    from qiskit.circuit import ParameterVector
    from qiskit.circuit.library import PauliEvolutionGate
    from qiskit.quantum_info import SparsePauliOp
    from qiskit_nature.second_q.mappers import JordanWignerMapper
    from qiskit_nature.second_q.operators import FermionicOp

    mapper = JordanWignerMapper()

    def mapped(operator: Terms) -> SparsePauliOp:
        labels = {
            " ".join(f"{'+' if creation else '-'}_{index}" for index, creation in monomial): coefficient
            for monomial, coefficient in operator.items()
        }
        return mapper.map(FermionicOp(labels, num_spin_orbitals=qubits))

    circuit = QuantumCircuit(qubits)
    for index in occupied:
        circuit.x(index)
    parameters = ParameterVector("theta", len(excitations))
    for parameter, term in zip(parameters, excitations, strict=True):
        # Pauli words within one excitation commute, making this product exact.
        for label, coefficient in mapped(excitation_generator(term)).to_list():
            gate = PauliEvolutionGate(SparsePauliOp(label), time=float(coefficient.real) * parameter)
            circuit.append(gate, range(qubits))
    return circuit.decompose(reps=2), parameters, mapped(terms)


def _pennylane_objective(observable, rotations, occupied, qubits: int) -> Objective:
    import pennylane as qml

    wires = tuple(range(qubits))
    operators = {"X": qml.X, "Y": qml.Y, "Z": qml.Z}
    coefficients, products = [], []
    for word, coefficient in observable:
        factors = [operators[letter](index) for index, letter in enumerate(word) if letter != "I"]
        coefficients.append(coefficient)
        products.append(qml.prod(*factors) if factors else qml.Identity(0))
    hamiltonian = qml.Hamiltonian(coefficients, products)

    @qml.qnode(qml.device("default.qubit", wires=wires), interface=None, diff_method=None)
    def circuit(values):
        for index in occupied:
            qml.X(index)
        for angle, words in zip(values, rotations, strict=True):
            for word, coefficient in words:
                qml.PauliRot(2 * angle * coefficient, word, wires=wires)
        return qml.expval(hamiltonian)

    return circuit


def _cudaq_objective(observable, rotations, occupied, qubits: int) -> Objective:
    import cudaq
    from cudaq import spin

    if cudaq.get_target().name not in {"qpp-cpu", "nvidia"}:
        raise RuntimeError("Set the CUDA-Q target to qpp-cpu or nvidia before benchmarking.")
    if rotations:
        kernel, parameters = cudaq.make_kernel(list)
    else:
        kernel, parameters = cudaq.make_kernel(), ()
    register = kernel.qalloc(qubits)
    for index in occupied:
        kernel.x(register[index])
    for index, words in enumerate(rotations):
        for word, coefficient in words:
            # CUDA-Q exp_pauli implements exp(+i * angle * P).
            kernel.exp_pauli(parameters[index] * -coefficient, register, word)

    operators = {"X": spin.x, "Y": spin.y, "Z": spin.z}
    hamiltonian = 0.0 * spin.i(0)
    for word, coefficient in observable:
        term = coefficient * spin.i(0)
        for index, letter in enumerate(word):
            if letter != "I":
                term = term * operators[letter](index)
        hamiltonian = hamiltonian + term

    def energy(values: np.ndarray) -> float:
        arguments = (values.tolist(),) if rotations else ()
        return float(cudaq.observe(kernel, hamiltonian, *arguments).expectation())

    return energy
