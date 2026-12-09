import json
from dataclasses import dataclass
from importlib.resources import files

import numpy as np
from numpy.typing import NDArray

from .molecules import PRESETS, Molecule


MAX_ORBITALS = 6


@dataclass(frozen=True)
class ActiveSpace:
    electrons: int
    orbitals: int

    def __post_init__(self) -> None:
        if not 1 <= self.orbitals <= MAX_ORBITALS:
            raise ValueError(f"The active space must contain 1 to {MAX_ORBITALS} spatial orbitals.")
        if not 1 <= self.electrons <= 2 * self.orbitals:
            raise ValueError("The active electron count must fit in the active orbitals.")


@dataclass(frozen=True)
class ElectronicStructure:
    one_body: NDArray[np.float64]
    two_body: NDArray[np.float64]  # (pq|rs), chemists' order
    particles: tuple[int, int]
    offset: float  # Nuclear repulsion and frozen-core energy
    hf_energy: float
    hf_method: str
    source: str
    frozen_orbitals: int = 0

    @property
    def orbitals(self) -> int:
        return len(self.one_body)


def prepare_electronic_structure(
    molecule: Molecule, active_space: ActiveSpace | None, source: str
) -> ElectronicStructure:
    if source not in {"auto", "pyscf"}:
        raise ValueError(f"Unknown electronic structure source {source!r}.")
    if source == "auto" and active_space is None and PRESETS.get(molecule.name) == molecule:
        data = json.loads(files("quantein").joinpath("data", "sto3g.json").read_text())
        row = data[molecule.name]
        return ElectronicStructure(
            np.array(row["one_body"]), np.array(row["two_body"]), tuple(row["particles"]),
            row["offset"], row["hf_energy"], row["hf_method"], "bundled-sto3g",
        )
    return _from_pyscf(molecule, active_space)


def _from_pyscf(molecule: Molecule, active_space: ActiveSpace | None) -> ElectronicStructure:
    try:
        from pyscf import ao2mo, gto, mcscf, scf
    except ImportError as error:
        raise RuntimeError("Install Quantein with the chemistry extra to calculate new integrals.") from error

    try:
        mol = gto.M(
            atom=[(symbol, (x, y, z)) for symbol, x, y, z in molecule.atoms],
            basis=molecule.basis, charge=molecule.charge, spin=molecule.multiplicity - 1,
            unit=molecule.unit, verbose=0,
        )
        alpha, beta = mol.nelec
    except (KeyError, RuntimeError, ValueError) as error:
        raise ValueError(f"Invalid PySCF molecule {molecule.name!r}: {error}") from error

    total_orbitals = mol.nao_nr()
    if active_space is None and total_orbitals > MAX_ORBITALS:
        raise ValueError(f"This basis has {total_orbitals} spatial orbitals. Supply an active space of at most {MAX_ORBITALS}.")
    space = active_space or ActiveSpace(alpha + beta, total_orbitals)
    frozen_electrons = alpha + beta - space.electrons
    frozen, remainder = divmod(frozen_electrons, 2)
    if remainder or not 0 <= frozen <= beta:
        raise ValueError("An active space can only freeze pairs of occupied alpha and beta electrons.")
    if alpha - frozen > space.orbitals or frozen + space.orbitals > total_orbitals:
        raise ValueError("The active orbitals must fit the basis and contain all remaining occupied orbitals.")
    particles = (alpha - frozen, beta - frozen)

    hf_method = "RHF" if mol.spin == 0 else "ROHF"
    mean_field = scf.RHF(mol) if mol.spin == 0 else scf.ROHF(mol)
    mean_field.chkfile = None
    mean_field.conv_tol = 1e-11
    hf_energy = float(mean_field.kernel())
    if not mean_field.converged or not np.isfinite(hf_energy):
        raise RuntimeError(f"{hf_method} did not converge for {molecule.name!r}.")

    # CASCI uses the first doubly occupied orbitals as the frozen core.
    order = np.argsort(-mean_field.mo_occ, kind="stable")
    orbitals = mean_field.mo_coeff[:, order]
    cas = mcscf.CASCI(mean_field, space.orbitals, particles, ncore=frozen)
    one_body, offset = cas.get_h1eff(orbitals)
    two_body = ao2mo.restore(1, cas.get_h2eff(orbitals), space.orbitals)
    return ElectronicStructure(one_body, two_body, particles, float(offset), hf_energy, hf_method, "pyscf", frozen)
