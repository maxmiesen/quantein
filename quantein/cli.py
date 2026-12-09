import argparse
import json
import sys
from dataclasses import asdict, replace

from .benchmark import BenchmarkResult, run_benchmark
from .cloud import PROVIDERS, HardwareConfig
from .electronic_structure import ActiveSpace
from .molecules import PRESETS, Molecule
from .simulators import BACKENDS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="quantein", description="Benchmark molecular ground-state energies.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("list", help="list the bundled STO-3G geometries")
    run = subcommands.add_parser("run", help="run classical and simulated quantum calculations")
    run.add_argument("presets", nargs="*", metavar="PRESET", help="preset names; defaults to all bundled presets")
    inputs = run.add_mutually_exclusive_group()
    inputs.add_argument("--xyz", help="read a single XYZ geometry")
    inputs.add_argument("--smiles", help="generate a 3D geometry with RDKit")
    run.add_argument("--unit", choices=("angstrom", "bohr"), help="XYZ coordinate unit; defaults to angstrom")
    run.add_argument("--basis", help="override the basis set; defaults to STO-3G")
    run.add_argument("--charge", type=int, help="override the net molecular charge")
    run.add_argument("--multiplicity", type=int, help="spin multiplicity, 2S+1")
    run.add_argument("--active", type=int, nargs=2, metavar=("ELECTRONS", "ORBITALS"), help="restrict the calculation to an active space")
    run.add_argument("--source", choices=("auto", "pyscf"), default="auto", help="use bundled integrals where available or force PySCF")
    run.add_argument("--backend", choices=BACKENDS, action="append", help="choose one or more local VQE backends; defaults to numpy")
    run.add_argument("--cudaq-target", choices=("qpp-cpu", "nvidia"), help="choose the CUDA-Q CPU or NVIDIA GPU simulator")
    run.add_argument("--classical", choices=("cpu", "cuda"), default="cpu", help="run exact diagonalization on CPU or NVIDIA CUDA")
    run.add_argument("--max-iterations", type=int, default=200, help="maximum BFGS iterations per simulator")
    run.add_argument("--format", choices=("table", "json"), default="table", help="output format")
    run.add_argument("--provider", choices=PROVIDERS, help="prepare a cloud measurement with the selected provider")
    run.add_argument("--device", help="provider backend name or Braket ARN")
    run.add_argument("--shots", type=int, help="shots per cloud measurement circuit; defaults to 1024")
    run.add_argument("--submit", action="store_true", help="submit cloud jobs and wait for results; provider charges may apply")
    args = parser.parse_args(argv)

    if args.command == "list":
        for name, molecule in PRESETS.items():
            elements = "–".join(atom[0] for atom in molecule.atoms)
            print(f"{name:<15} {elements}  {molecule.atoms[1][3]:g} bohr  "
                  f"charge {molecule.charge:+d}  multiplicity {molecule.multiplicity}")
        return 0

    try:
        molecules = _molecules(args)
        if args.provider:
            shots = args.shots if args.shots is not None else 1024
            hardware = HardwareConfig(args.provider, args.device or "", shots, args.submit)
        elif args.submit or args.device is not None or args.shots is not None:
            raise ValueError("--device, --shots, and --submit require --provider.")
        else:
            hardware = None
        active = ActiveSpace(*args.active) if args.active else None
        backends = args.backend or ("numpy",)
        if args.cudaq_target and "cudaq" not in backends:
            raise ValueError("--cudaq-target requires --backend cudaq.")
        if "cudaq" in backends:
            _configure_cudaq(args.cudaq_target or "qpp-cpu")
        reports = [run_benchmark(
            molecule, active_space=active, source=args.source, backends=backends,
            classical=args.classical, max_iterations=args.max_iterations, hardware=hardware,
            on_submit=lambda identifier: print(f"Submitted job {identifier}", file=sys.stderr, flush=True),
        ) for molecule in molecules]
    except (OSError, RuntimeError, ValueError) as error:
        print(f"quantein: {error}", file=sys.stderr)
        return 1

    if args.format == "json":
        print(json.dumps([asdict(report) for report in reports], indent=2, allow_nan=False))
    else:
        for index, report in enumerate(reports):
            if index:
                print()
            _print_report(report)
    return 0


def _configure_cudaq(target: str) -> None:
    try:
        import cudaq
    except ImportError as error:
        raise RuntimeError("Install Quantein with the cudaq extra to select a CUDA-Q simulator.") from error
    if target == "nvidia":
        cudaq.set_target(target, option="fp64")
    else:
        cudaq.set_target(target)


def _molecules(args: argparse.Namespace) -> list[Molecule]:
    if args.presets and (args.xyz or args.smiles):
        raise ValueError("Choose preset names, --xyz, or --smiles.")
    if args.unit and not args.xyz:
        raise ValueError("--unit applies to XYZ input.")
    settings = {key: getattr(args, key) for key in ("basis", "charge", "multiplicity") if getattr(args, key) is not None}
    if args.xyz:
        if args.unit:
            settings["unit"] = args.unit
        return [Molecule.from_xyz(args.xyz, **settings)]
    if args.smiles:
        if args.charge is not None:
            raise ValueError("Encode the formal charge in the SMILES string.")
        return [Molecule.from_smiles(args.smiles, **settings)]

    molecules = []
    for name in dict.fromkeys(args.presets or PRESETS):
        if name not in PRESETS:
            raise ValueError(f"Unknown preset {name!r}. Use 'quantein list' to show available presets.")
        molecules.append(replace(PRESETS[name], **settings))
    return molecules


def _print_report(report: BenchmarkResult) -> None:
    alpha, beta = report.active_particles
    print(f"{report.molecule.name}  {report.molecule.basis}  ({alpha}α, {beta}β)  "
          f"{report.qubits} qubits  {report.determinants} determinants")
    print(f"{'Method':<8} {'Backend':<16} {'Energy (Ha)':>16} {'Δ vs FCI (mHa)':>16} {'Seconds':>9}  Status")
    for result in report.results:
        elapsed = f"{result.elapsed_seconds:.3f}" if result.elapsed_seconds is not None else "—"
        status = "Converged" if result.converged else "Did not converge"
        error_millihartree = round(1000 * result.error_vs_fci_hartree, 6) or 0.0
        print(f"{result.method:<8} {result.backend:<16} {result.energy_hartree:16.10f} "
              f"{error_millihartree:16.6f} {elapsed:>9}  {status}")
    if report.hardware:
        hardware = report.hardware
        print(f"{hardware.provider}/{hardware.device}  {hardware.measurement_circuits} measurement circuits  "
              f"{hardware.shots_per_circuit} shots per circuit  {hardware.status}")
        if hardware.energy_hartree is not None:
            print(f"Measured {hardware.energy_hartree:.10f} ± {hardware.standard_error_hartree:.6f} Ha  "
                  f"Δ vs {hardware.simulated_backend} {hardware.delta_vs_simulation_hartree:+.6f} Ha  "
                  f"Δ vs FCI {hardware.delta_vs_fci_hartree:+.6f} Ha")
