from dataclasses import dataclass
from math import isfinite
from pathlib import Path


Atom = tuple[str, float, float, float]


@dataclass(frozen=True)
class Molecule:
    name: str
    atoms: tuple[Atom, ...]
    charge: int = 0
    multiplicity: int = 1
    basis: str = "sto-3g"
    unit: str = "bohr"

    def __post_init__(self) -> None:
        if not self.atoms or not self.basis.strip():
            raise ValueError("A molecule needs at least one atom and a basis set.")
        if self.unit not in {"angstrom", "bohr"}:
            raise ValueError("Geometry unit must be angstrom or bohr.")
        if self.multiplicity < 1:
            raise ValueError("Spin multiplicity must be positive.")
        positions = set()
        for symbol, *coordinates in self.atoms:
            if not symbol.isascii() or not symbol.isalpha() or len(symbol) > 2:
                raise ValueError(f"Invalid element symbol {symbol!r}.")
            if len(coordinates) != 3 or not all(map(isfinite, coordinates)):
                raise ValueError("Each atom needs three finite Cartesian coordinates.")
            position = tuple(coordinates)
            if position in positions:
                raise ValueError("Two atoms cannot occupy the same position.")
            positions.add(position)

    @classmethod
    def from_xyz(cls, path: str | Path, **settings) -> "Molecule":
        path = Path(path)
        lines = path.read_text(encoding="utf-8").rstrip().splitlines()
        try:
            count = int(lines[0])
            atoms = tuple(_parse_atom(line) for line in lines[2:])
        except (IndexError, ValueError) as error:
            raise ValueError(f"Invalid XYZ file {path}.") from error
        if count != len(atoms) or count < 1:
            raise ValueError(f"XYZ atom count does not match the coordinates in {path}.")
        settings.setdefault("unit", "angstrom")
        return cls(path.stem, atoms, **settings)

    @classmethod
    def from_smiles(
        cls, smiles: str, *, basis: str = "sto-3g", multiplicity: int = 1, seed: int = 42
    ) -> "Molecule":
        try:
            from rdkit import Chem
            from rdkit.Chem import AllChem
        except ImportError as error:
            raise RuntimeError("Install Quantein with the smiles extra to use RDKit.") from error

        molecule = Chem.MolFromSmiles(smiles)
        if molecule is None or molecule.GetNumAtoms() == 0:
            raise ValueError(f"Invalid SMILES {smiles!r}.")
        if len(Chem.GetMolFrags(molecule)) != 1:
            raise ValueError("SMILES geometry generation requires a single connected molecule.")
        molecule = Chem.AddHs(molecule)
        options = AllChem.ETKDGv3()
        options.randomSeed = seed
        if AllChem.EmbedMolecule(molecule, options) < 0:
            raise ValueError("RDKit could not generate a conformer. Supply an XYZ geometry.")

        geometry = molecule.GetConformer().GetPositions()
        atoms = tuple(
            (atom.GetSymbol(), *map(float, coordinates))
            for atom, coordinates in zip(molecule.GetAtoms(), geometry, strict=True)
        )
        return cls(smiles, atoms, Chem.GetFormalCharge(molecule), multiplicity, basis, "angstrom")


def _parse_atom(line: str) -> Atom:
    symbol, x, y, z = line.split()
    return symbol.capitalize(), float(x), float(y), float(z)


PRESETS = {
    "h2": Molecule("h2", (("H", 0, 0, 0), ("H", 0, 0, 1.4))),
    "h2-stretched": Molecule("h2-stretched", (("H", 0, 0, 0), ("H", 0, 0, 3.0))),
    "heh-plus": Molecule("heh-plus", (("He", 0, 0, 0), ("H", 0, 0, 1.4632)), charge=1),
    "h2-plus": Molecule("h2-plus", (("H", 0, 0, 0), ("H", 0, 0, 2.0)), charge=1, multiplicity=2),
}
