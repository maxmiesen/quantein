import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quantein import PRESETS, ActiveSpace, HardwareConfig, Molecule, run_benchmark
from quantein.cloud import group_statistics


def installed(*modules: str) -> bool:
    return all(importlib.util.find_spec(module) is not None for module in modules)


class BenchmarkTests(unittest.TestCase):
    def test_bundled_ground_state_energies(self):
        targets = {
            "h2": -1.1372759436,
            "h2-stretched": -0.9851568244,
            "heh-plus": -2.8514661804,
            "h2-plus": -0.5826953681,
        }
        for name, target in targets.items():
            with self.subTest(molecule=name):
                result = run_benchmark(PRESETS[name])
                hartree_fock, exact, vqe = result.results
                self.assertEqual(result.integral_source, "bundled-sto3g")
                self.assertEqual(result.qubits, 4)
                self.assertGreaterEqual(hartree_fock.energy_hartree + 1e-10, exact.energy_hartree)
                self.assertAlmostEqual(exact.energy_hartree, target, places=9)
                self.assertAlmostEqual(vqe.energy_hartree, exact.energy_hartree, places=8)
                self.assertTrue(vqe.converged)
        self.assertEqual(result.active_particles, (1, 0))

    def test_reports_optimizer_iteration_limit(self):
        vqe = run_benchmark(PRESETS["h2-stretched"], max_iterations=1).results[-1]
        self.assertFalse(vqe.converged)
        self.assertGreater(vqe.error_vs_fci_hartree, 0)

    def test_hydrogen_presets_compare_the_same_two_bond_lengths(self):
        short = run_benchmark(PRESETS["h2"])
        long = run_benchmark(PRESETS["h2-stretched"])
        comparison = short.bond_stretch
        self.assertEqual(comparison, long.bond_stretch)
        self.assertEqual((comparison.shorter_distance_bohr, comparison.longer_distance_bohr), (1.4, 3.0))
        self.assertAlmostEqual(comparison.energy_increase_hartree, 0.1521191192, places=9)
        self.assertAlmostEqual(comparison.shorter_hf_gap_hartree, 0.0205616186, places=9)
        self.assertAlmostEqual(comparison.longer_hf_gap_hartree, 0.0998818243, places=9)
        self.assertIsNone(run_benchmark(PRESETS["h2-plus"]).bond_stretch)

    def test_xyz_accepts_blank_comment_and_validates_count(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "h2.xyz"
            path.write_text("2\n\nH 0 0 0\nH 0 0 0.74\n\n")
            molecule = Molecule.from_xyz(path)
            self.assertEqual(molecule.unit, "angstrom")
            self.assertEqual(molecule.atoms[1], ("H", 0, 0, 0.74))
            path.write_text("2\n\nH 0 0 0\n")
            with self.assertRaisesRegex(ValueError, "atom count"):
                Molecule.from_xyz(path)

    @unittest.skipUnless(installed("pyscf"), "PySCF extra is unavailable")
    def test_pyscf_matches_bundled_geometry_and_independent_active_space_fci(self):
        from pyscf import fci

        from quantein.electronic_structure import prepare_electronic_structure

        for name in PRESETS:
            with self.subTest(molecule=name):
                exact = run_benchmark(PRESETS[name], source="pyscf").results[1]
                bundled = run_benchmark(PRESETS[name]).results[1]
                self.assertAlmostEqual(exact.energy_hartree, bundled.energy_hartree, places=7)

        molecule = Molecule("LiH", (("Li", 0, 0, 0), ("H", 0, 0, 3.0)))
        active = ActiveSpace(2, 3)
        integrals = prepare_electronic_structure(molecule, active, "pyscf")
        expected, _ = fci.direct_spin1.FCI().kernel(
            integrals.one_body, integrals.two_body, 3, (1, 1), ecore=integrals.offset,
        )
        report = run_benchmark(molecule, active_space=active)
        self.assertEqual(report.frozen_orbitals, 1)
        self.assertAlmostEqual(report.results[1].energy_hartree, expected, places=9)

    def test_optional_simulators(self):
        dependencies = {
            "pennylane": ("pennylane", "openfermion"),
            "qiskit": ("qiskit", "qiskit_nature"),
            "cudaq": ("cudaq", "openfermion"),
        }
        for backend, modules in dependencies.items():
            with self.subTest(backend=backend):
                if not installed(*modules):
                    self.skipTest(f"{backend} extra is unavailable")
                report = run_benchmark(PRESETS["heh-plus"], backends=("numpy", backend))
                self.assertAlmostEqual(report.results[-1].energy_hartree, report.results[-2].energy_hartree, places=7)


class CloudMeasurementTests(unittest.TestCase):
    def test_group_statistics_preserves_covariance_and_bit_order(self):
        terms = [(0b01, 0.2), (0b11, 0.3)]
        mean, variance, shots = group_statistics(terms, {"00": 3, "01": 1})
        self.assertEqual(shots, 4)
        self.assertAlmostEqual(mean, 0.25)
        self.assertAlmostEqual(variance, 0.0625)
        with self.assertRaisesRegex(RuntimeError, "fewer than two"):
            group_statistics(terms, {"00": 1})

    def test_hardware_selection_defaults_to_preview(self):
        self.assertFalse(HardwareConfig("ibm", "device").submit)
        with self.assertRaisesRegex(ValueError, "two shots"):
            HardwareConfig("ibm", "device", shots=1)

    @unittest.skipUnless(installed("qiskit", "qiskit_nature"), "Qiskit extra is unavailable")
    def test_cloud_readout_matches_local_energy(self):
        from qiskit.quantum_info import Statevector

        shots = 10_000_000

        def local_counts(config, circuits, on_submit):
            counts = []
            for circuit in circuits:
                state = Statevector.from_instruction(circuit.remove_final_measurements(inplace=False))
                counts.append({label: round(shots * weight) for label, weight in state.probabilities_dict().items()})
            return counts, ("local-test",)

        with patch("quantein.cloud._submit", side_effect=local_counts) as submit:
            preview = run_benchmark(PRESETS["heh-plus"], hardware=HardwareConfig("ibm", "device"))
            submit.assert_not_called()
            measured = run_benchmark(PRESETS["heh-plus"], hardware=HardwareConfig("ibm", "device", shots, True))
            submit.assert_called_once()

        self.assertEqual(preview.hardware.status, "preview")
        self.assertGreater(preview.hardware.measurement_circuits, 1)
        self.assertEqual(measured.hardware.job_ids, ("local-test",))
        self.assertAlmostEqual(measured.hardware.delta_vs_simulation_hartree, 0.0, places=6)
