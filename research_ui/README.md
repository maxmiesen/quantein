# QUANTEIN research workspace

From the project root, run the server with the Python environment that has Quantein's dependencies installed.

```sh
python -m research_ui.server
```

Open [localhost:8765](http://localhost:8765). Pass `--port` to choose a different port.

- **Molecules** previews a bundled preset or an XYZ upload with Cartesian coordinates in ångströms. Uploads support up to 64 KB and 500 atoms.
- **Experiments** runs Quantein's Python benchmark. NumPy can run the bundled presets with the base dependencies. Install the `chemistry` extra to run uploaded geometries or recalculate integrals with a different basis or active space. The other simulators require their corresponding extras.
- **Execution** offers CUDA exact diagonalization on a GPU host and cloud measurement through IBM Quantum, Amazon Braket, or Azure Quantum. Preview needs the `qiskit` extra. Submission uses the selected provider extra and the credentials configured on the server. See the [project README](../README.md) for setup.
- **Results** shows the energy lowered beyond Hartree–Fock, the share of that lowering recovered by each simulator, and a plain-English interpretation. The two bundled neutral H₂ presets also compare the energies at 1.4 and 3.0 bohr. The browser keeps the most recent 20 runs. JSON exports include the benchmark data and interpretation.
