# Quantein

Quantein benchmarks molecular ground-state energies at a fixed geometry. It reports Hartree–Fock, exact diagonalization in the selected determinant space, and variational quantum eigensolver (VQE) estimates. All energies are in Hartree and include nuclear repulsion and any frozen-core energy.

## Run locally

Python 3.11 or newer is required.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
quantein list
quantein run
quantein run h2 heh-plus --format json > benchmark.json
```

`python -m quantein` is also available from the project directory if NumPy and SciPy are already installed. The bundled STO-3G inputs cover neutral H₂ at two separations, HeH⁺, and the open-shell H₂⁺ ion. The table shows the difference from full configuration interaction (FCI) in millihartree. JSON also includes the geometry, active space, integral source, timings, optimized parameters, and optimizer status.

For the research workspace, run `python -m research_ui.server` from the project directory and open [the local workspace](http://localhost:8765). Under **Experiments**, choose a solver and expand **Cloud quantum hardware** to preview or submit a measurement.

## Vercel workspace

Deploy from the project root. The interface and Python Functions share one URL. The Functions serve the molecular library, XYZ preview, and benchmarks through the same API as the local workspace. The hosted runtime installs PySCF and the NumPy and Qiskit simulators. It supports cloud measurement previews. Use the private workspace or CLI for paid provider jobs and CUDA execution.

```sh
vercel link --project quantein
vercel deploy
```

Open the preview URL, select **Hydrogen**, and run an experiment. The STO-3G FCI reference should be −1.13727594 Ha. [Vercel Python Functions](https://vercel.com/docs/functions/runtimes/python) · [Vercel CLI deployment](https://vercel.com/docs/projects/deploy-from-cli)

## Bundled benchmarks

| Preset | Hartree–Fock (Ha) | FCI (Ha) | NumPy VQE (Ha) |
| --- | ---: | ---: | ---: |
| `h2` | −1.1167143251 | −1.1372759436 | −1.1372759436 |
| `h2-stretched` | −0.8852750001 | −0.9851568244 | −0.9851568244 |
| `heh-plus` | −2.8418364993 | −2.8514661804 | −2.8514661804 |
| `h2-plus` | −0.5826953681 | −0.5826953681 | −0.5826953681 |

The bundled integrals were calculated from contracted Gaussian integrals and RHF or ROHF orbitals using the hydrogen and helium STO-3G parameters distributed with PySCF. `--source pyscf` recomputes those inputs. [STO-3G basis data](https://github.com/pyscf/pyscf/blob/master/pyscf/gto/basis/sto-3g.dat) · [PySCF](https://pyscf.org/)

### Other molecules and simulators

```sh
python -m pip install -e '.[chemistry,smiles,pennylane,qiskit]'
quantein run --xyz water.xyz --active 4 4
quantein run --smiles 'O' --active 4 4
quantein run h2 --source pyscf --backend numpy --backend pennylane --backend qiskit
```

XYZ defaults to ångströms. `--unit bohr` selects bohr. PySCF supplies integrals for new geometries, basis overrides, and active spaces. `--active ELECTRONS ORBITALS` freezes doubly occupied orbitals below the active space and leaves higher virtual orbitals empty. RDKit embeds a seeded conformer from SMILES. Use XYZ to supply a specific reference geometry. [PySCF molecular structure](https://pyscf.org/user/gto.html) · [RDKit](https://www.rdkit.org/)

The exact calculation and VQE use the same Hamiltonian in a sector with fixed alpha and beta electron counts. The calculation fixes the spin projection through the input multiplicity and allows any total spin compatible with that projection. The active-space solver supports up to six spatial orbitals (12 Jordan–Wigner qubits). Each simulator uses the same Hartree–Fock starting state, ordered product of spin-preserving single and double excitations, and SciPy BFGS optimizer. The VQE result is a variational estimate and reports optimizer convergence separately from its error against FCI. [PennyLane](https://docs.pennylane.ai/en/stable/) · [Qiskit Nature](https://qiskit-community.github.io/qiskit-nature/) · [OpenFermion](https://quantumai.google/openfermion)

### Cloud quantum hardware

Cloud operations evaluate the locally optimized VQE circuit at fixed parameters. Quantein groups qubit-wise commuting Pauli terms into measurement circuits and reports measured energy, shot-based standard error, and differences from the local simulation and FCI. This standard error captures sampling uncertainty. Device noise and calibration errors can affect the observed energy.

| Provider | Install extra | Device and credentials |
| --- | --- | --- |
| IBM Quantum | `ibm` | IBM backend name and a configured Qiskit Runtime account. [IBM SamplerV2](https://quantum.cloud.ibm.com/docs/en/api/qiskit-ibm-runtime/server-side-sampler-sampler-v2) |
| Amazon Braket | `braket` | Device ARN or backend name and configured AWS credentials with Braket and output-bucket access. [Braket provider guide](https://qiskit-braket-provider.readthedocs.io/en/stable/quickstart_guide.html) |
| Azure Quantum | `azure` | Qiskit-compatible target name, `AZURE_QUANTUM_RESOURCE_ID`, and Azure credentials with workspace access. [Azure Quantum Qiskit guide](https://learn.microsoft.com/en-us/azure/quantum/how-to-submit-jobs-python) |

Preview calculates the number of circuits and shots without contacting the provider. Install its extra and add `--submit` to run the selected molecules, wait for results, and include job IDs in the report. A submission can incur provider charges.

```sh
python -m pip install -e '.[qiskit]'
quantein run h2 --provider ibm --device YOUR_IBM_BACKEND --shots 1000

python -m pip install -e '.[ibm]'
quantein run h2 --provider ibm --device YOUR_IBM_BACKEND --shots 1000 --submit --format json

python -m pip install -e '.[braket]'
quantein run h2 --provider braket --device YOUR_BRAKET_DEVICE_ARN --shots 1000 --submit

python -m pip install -e '.[azure]'
AZURE_QUANTUM_RESOURCE_ID='YOUR_WORKSPACE_RESOURCE_ID' quantein run h2 \
  --provider azure --device YOUR_AZURE_TARGET --shots 1000 --submit
```

### NVIDIA GPU hosts

Run Quantein on a Linux NVIDIA GPU host with CUDA 12 support. `--classical cuda` runs the FCI eigensolve through CuPy. `--backend cudaq --cudaq-target nvidia` runs the VQE circuit evaluations through CUDA-Q in double precision. Integral generation and the SciPy optimizer run on the CPU. CUDA-Q also supports CPU simulation with `--backend cudaq --cudaq-target qpp-cpu`. [CUDA-Q simulators](https://nvidia.github.io/cuda-quantum/latest/using/backends/sims/svsims.html) · [CuPy eigensolver](https://docs.cupy.dev/en/stable/reference/generated/cupy.linalg.eigvalsh.html)

```sh
python -m pip install -e '.[cuda,cudaq]'
quantein run h2 --classical cuda --backend cudaq --cudaq-target nvidia
```

## Python API

```python
from quantein import PRESETS, run_benchmark

report = run_benchmark(PRESETS["heh-plus"])
for result in report.results:
    print(result.method, result.energy_hartree, result.error_vs_fci_hartree)
```

Run the local test suite with `python -m unittest discover -s tests -v`. Optional integration checks run when the corresponding packages are installed. The cloud readout test uses simulated counts and does not submit jobs.
