from itertools import combinations, product

import numpy as np

from .electronic_structure import ElectronicStructure


# Each ladder operator is (spin-orbital index, creation flag), in operator order.
Monomial = tuple[tuple[int, bool], ...]
Terms = dict[Monomial, complex]


def fermionic_hamiltonian(structure: ElectronicStructure) -> Terms:
    orbitals = structure.orbitals
    terms = {(): complex(structure.offset)}
    for p, q in np.argwhere(abs(structure.one_body) > 1e-12):
        for spin in (0, orbitals):
            terms[((int(p) + spin, True), (int(q) + spin, False))] = structure.one_body[p, q]

    for indices in np.argwhere(abs(structure.two_body) > 1e-12):
        p, q, r, s = map(int, indices)
        coefficient = 0.5 * structure.two_body[p, q, r, s]
        for spin, other in product((0, orbitals), repeat=2):
            if p + spin != r + other and s + other != q + spin:
                term = ((p + spin, True), (r + other, True), (s + other, False), (q + spin, False))
                terms[term] = coefficient
    return terms


def reference_occupation(orbitals: int, particles: tuple[int, int]) -> tuple[int, ...]:
    alpha, beta = particles
    return (*range(alpha), *range(orbitals, orbitals + beta))


def excitations(orbitals: int, particles: tuple[int, int]) -> tuple[Monomial, ...]:
    occupied = reference_occupation(orbitals, particles)
    virtual = sorted(set(range(2 * orbitals)).difference(occupied))
    result = []
    for rank in (1, 2):
        for source, target in product(combinations(occupied, rank), combinations(virtual, rank)):
            if sum(i < orbitals for i in source) == sum(i < orbitals for i in target):
                result.append(tuple((i, True) for i in target) + tuple((i, False) for i in reversed(source)))
    return tuple(result)


def excitation_generator(excitation: Monomial) -> Terms:
    adjoint = tuple((index, not creation) for index, creation in reversed(excitation))
    return {excitation: 1j, adjoint: -1j}


def determinant_indices(orbitals: int, particles: tuple[int, int]) -> np.ndarray:
    alpha, beta = particles
    alpha_states = [sum(1 << i for i in occupied) for occupied in combinations(range(orbitals), alpha)]
    beta_states = [sum(1 << i for i in occupied) for occupied in combinations(range(orbitals, 2 * orbitals), beta)]
    return np.array(sorted(a | b for a, b in product(alpha_states, beta_states)), dtype=np.int64)


def ladder_action(term: Monomial, states: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the source, target and sign of each nonzero monomial action."""
    columns = np.arange(len(states))
    target = states.copy()
    signs = np.ones(len(states), dtype=np.int8)
    for index, creation in reversed(term):
        bit = 1 << index
        allowed = ((target & bit) != 0) != creation
        columns = columns[allowed]
        target = target[allowed]
        signs = signs[allowed]
        parity = np.bitwise_count(target & (bit - 1)).astype(np.int8) % 2
        signs *= 1 - 2 * parity
        target ^= bit
    return states[columns], target, signs


def determinant_matrix(terms: Terms, states: np.ndarray, qubits: int) -> np.ndarray:
    indices = np.full(1 << qubits, -1)
    indices[states] = np.arange(len(states))
    matrix = np.zeros((len(states), len(states)))
    for term, coefficient in terms.items():
        source, target, signs = ladder_action(term, states)
        matrix[indices[target], indices[source]] += coefficient.real * signs
    return matrix
