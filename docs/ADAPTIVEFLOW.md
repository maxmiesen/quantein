# Local AdaptiveFlow integration

Quantein defaults to AdaptiveFlow-VS for Vina jobs. Select **Direct Vina** to reproduce the older invocation. Both routes use the same numerical engine. Use **Rigid search** for a separate experimental shape calculation. Selecting both Vina routes measures integration consistency only.

## Retained implementation

The [Nature Biotechnology paper](https://doi.org/10.1038/s41587-026-03217-x) names the two repositories under Code availability. Older README links and merge messages use LigandUniverse names. The checked-out remotes match the publication. Both v1.0.0 tags resolve to the commits below. This establishes provenance by cross-reference and content hashes. No maintainer signing key has been verified.

| Component | Immutable snapshot | Executed source |
|---|---|---|
| AdaptiveFlow-VS | [e1f09e04a1f3026655f38e36bd1edf423b0d61d6](https://github.com/QuantumAI4Bio/AdaptiveFlow-VS/tree/e1f09e04a1f3026655f38e36bd1edf423b0d61d6) | tools/templates/afvs_run.py and create_todofile_atg-primaryscreen.py |
| AdaptiveFlow-LP | [b201c28d48fbaec75b6610fe403cfabeaaf6495d](https://github.com/QuantumAI4Bio/AdaptiveFlow-LP/tree/b201c28d48fbaec75b6610fe403cfabeaaf6495d) | tools/aflp_run.py |

The [upstream inventory](adaptiveflow-inventory.json) records all 197 VS and 25 LP tree entries by Git object ID, size and retention status. The local audit read all blobs, scanned headers and checked retained bytes. The executable paths and architecture were reviewed in detail. The inventory does not establish rights or scientific validity for untested third-party programs.

The Quantein-controlled source snapshot under [third_party/adaptiveflow](../third_party/adaptiveflow) contains unchanged tools, control templates, README files and notices. Sample task lists, binary tool bundles, example collections, infrastructure and tutorials are outside the runtime subset. The two ignored acquisition checkouts under .local/upstream-VS and .local/upstream-LP are only needed to repeat the source audit. Do not distribute those checkouts. The [manifest](../third_party/adaptiveflow/manifest.json) holds hashes of 45 files and the 58 upstream program registrations. Only the Vina docking handler is enabled from that list. The [license review](../LICENSE-NOTES) is a release gate.

## Execution boundaries

Upstream divides libraries into meta-tranches, tranches, collections and ligands. Control files and task lists describe collections and scenarios. Preparation scripts pack work units, then launch batch jobs and subjobs against shared storage or cloud resources. LP can standardize structures, enumerate chemical states, assign tranches and generate conformers. VS stages inputs, calls program handlers, interprets outputs and assembles results. Its adaptive tranche guidance (ATG) selector uses prescreening evidence to choose collections for a primary screen.

Quantein uses these parts locally.

1. API sessions scope every job, input, pose and export to its owning project. A submitted request must include explicit approval. The database holds job state and revision-checked snapshots. The second migration indexes worker claims. The local worker polls SQLite. Compose uses PostgreSQL row locks and Valkey wakeups. Each worker claims one project at a time. Scale workers across independent projects. Within a campaign, attempts are sequential.
2. The worker starts credential-filtered process groups in private temporary directories. Cancellation stops the group. Each computational stage has a 300-second wall limit. Engine CPU count is one. The Linux Compose worker runs as UID 10001 on an internal network with read-only root, restricted capabilities, bounded memory, processes and CPU. Local development shares the user's OS account. This is weaker isolation than a hardened multi-tenant installation.
3. Receptor preparation uses Quantein's existing Meeko or Open Babel route. The original AFVS recipe expects prepared receptors. No general-purpose protein repair is inferred. PDBQT mapping must preserve all ligand heavy atoms. See [preparation assumptions](SCIENCE.md).
4. [The bridge](../scientific/afvs.py) supplies a single fixed Vina scenario to the original docking_process_batch. Upstream stages inputs, constructs the command, launches it and extracts the top score from stdout. The executable shim accepts a fixed set of numerical parameters and filenames and delegates to the pinned Webina build. It accepts no user-supplied executables, file paths or free-form configs. No upstream tools/bin program runs. Quantein checks the upstream first-mode score against the PDBQT score within 0.005 kcal/mol, reconstructs each pose in input atom order and runs PoseBusters plus geometry checks. Engine logs, configuration, AFVS summary, raw output and SDF files remain in the session.
5. Local commands and optional private Ollama/Qwen use the same action schema. The server chooses eligible tools and computes explanations from stored results. A requested library size never authorizes a run. No hosted AdaptiveFlow service, managed scheduler, cloud credentials, model checkpoint or public database is needed for local sample computations.

## Screening a library

From the explorer choose **Screen library**, or ask the agent to screen a library. Use a local ASCII .smi file with one connected SMILES and an optional unique ID per row, separated by whitespace, without a header. IDs start with a letter or digit and allow letters, numbers, dots, underscores and hyphens. The [small test library](../tests/data/l99a.smi) contains no experimental labels.

- Choose the receptor and a box via pocket suggestions, selected residues or manual coordinates. Review the preparation method, engine effort, number of modes, sampling seed, pilot size, total AFVS budget and optional rigid cross-checks.
- Up to 10,000 rows and 1 MB per input, 2–80 heavy atoms per campaign compound, 1–12 pilot rows, 2–24 AFVS attempts including the pilot, up to four additional cross-checks and four poses per attempt. Total effort times attempted runs cannot exceed 96. A 10,000-row upload does not request 10,000 dockings. Large or exhaustive production campaigns require further capacity and validation.
- [Library processing](../scientific/library.py) uses RDKit for sanitization, exact isomeric canonical deduplication, mass and calculated logP filters. LP tranche_assignment uses the mass partitions 200/300/400/450 Da and logP partitions 0/2/3/4/5. Quantein shuffles within groups with the plan seed and takes a round-robin pilot in descending group size. LP rdkit_generate_conformation generates four ETKDGv3 conformers and selects by UFF energy. Ionization and specified stereochemistry follow the SMILES. Unspecified stereochemistry, protonation or tautomerism can affect results. The unchanged LP routine leaves its embedding seed unset. Replay from the saved 3D ligand.sdf for the exact input.
- ATG consumes the observed pilot scores, a local Parquet collection table and tranche counts. Each held-out row is one collection. The unmodified upstream script selects by minimum or mean pilot score in each observed tranche. Groups without successful pilot scores cannot enter the primary selection. Missing groups or failures may leave budget unused. The full tranche map, actual pilot CSV, Parquet inputs, selector log and todo file are retained when selection occurs. The original library is retained privately.
- Ranking uses the first mode per successful AFVS run in ascending score order. Ties are ordered by input identifier. Failed attempts and unscored rows receive no rank. Geometry flags are visible, never used to fabricate adjusted scores. Optional cross-checks use the exact generated ligand and box for the leading candidates. Rigid shape scores have their own units. No crystal coordinates or activity labels enter the selector or ranking. Experimental reference measurements are post hoc.

## Validation on this checkout

Known-site redocking used one CPU, a 12 Å box, four requested modes, seed 41 and effort 2. [Complete paired data](redocking.json) includes all scores, pose RMSDs, geometry, CPU time and hardware. The top mode is predetermined by Vina ordering. The smoke gate requires top RMSD below 2 Å, identical prepared and output PDBQT files, matching model scores and no failed top-pose PoseBusters checks. The 181L control also has a fixed score and RMSD tolerance.

| Complex | Preparation | Top Vina kcal/mol | Top RMSD Å | Direct → AFVS wall s | Direct → AFVS peak MiB |
|---|---|---:|---:|---:|---:|
| [181L](https://www.rcsb.org/structure/181L) T4 L99A / benzene | Meeko | −5.453 | 0.9150 | 3.856 → 3.957 | 434.4 → 433.3 |
| [4W53](https://www.rcsb.org/structure/4W53) T4 L99A / toluene | Open Babel | −6.397 | 0.4452 | 1.758 → 1.868 | 435.2 → 435.8 |
| [3PTB](https://www.rcsb.org/structure/3PTB) bovine trypsin / benzamidine | Meeko | −6.039 | 0.3953 | 4.090 → 4.226 | 454.8 → 454.8 |

All six paired runs succeeded. The prepared files and full output poses matched byte for byte within each pair. All 22 reported top-mode PoseBusters checks passed per case. No top-mode distance, bond or overlap flags were observed. Wall time covers preparation through validation. Peak memory is the larger of process and largest child RSS. Single-run timings include adapter overhead and cannot establish a speed advantage.

The benchmark discloses the binding sites. Ligands are independent idealized rings or an RDKit-generated protonated benzamidine (ETKDGv3 seed 41, UFF). Receptor-frame heavy-atom RMSD uses benzene ring symmetries, the two ring directions for toluene and the two ring directions plus equivalent amidinium nitrogen exchange for benzamidine. No alignment to the reference ligand occurs. 4W53 MBN has fractional occupancy. Meeko failed on unresolved side-chain atoms including ASN A163. Both comparison arms therefore use Open Babel for that structure. Ions such as 3PTB calcium, waters and cofactors are excluded. The live public integration test compared every ATOM and HETATM record in both additional fixtures to RCSB after trimming trailing whitespace.

### Experimental screening subset

The [selection and results](enrichment.json) use six reported binders and six nonbinders from [Table 4 of the L99A study](https://pmc.ncbi.nlm.nih.gov/articles/PMC3145410/). Nonbinder is assay-specific. The separate binary labels are read only after scoring. The library is a small, balanced, hand-selected subset, with no generalization claim. Both screens used the known 181L site with Meeko, two requested modes, effort 2, seed 41, a three-row pilot and minimum-score ATG.

| Run | Vina scored | Rigid checks | Failures | Binders in top 3 | EF at 3 | Wall s |
|---|---:|---:|---:|---:|---:|---:|
| Adaptive | 6 of 12 | 1 | 0 | 3 | 2.0 | 28.775 |
| Exhaustive control | 12 of 12 | 0 | 0 | 3 | 2.0 | 53.657 |

EF at 3 divides the fraction of reported binders among the three highest-ranked scored compounds by 6/12. There was no cutoff tie. Adaptive screening selected ethylbenzene, propylbenzene and m-xylene at the top. The control ranked indole and toluene first and second. Both were in the held-out pool and outside the adaptive budget. Only one of the three highest-ranked control compounds appeared in the adaptive top three. This illustrates a loss that enrichment alone hides. The rigid and AFVS top ethylbenzene poses differed by 0.8521 Å using atom order. Neither prediction implies experimental efficacy. The timings cover different numbers of calculations. These data cannot establish a general speed or accuracy improvement.

## Reproduce and maintain

Run from the checkout after local setup.

```sh
.venv/bin/python scripts/verify_sources.py
.venv/bin/python -m pytest -q
.venv/bin/python -m tests.test_adaptiveflow
.venv/bin/python -m tests.screening
```

The last two commands overwrite local benchmark reports and generate .local/adaptiveflow-redocking.zip and .local/adaptiveflow-screening.zip. The reports in this document describe the recorded run. The [fixture hashes](../tests/fixtures.json), [package metadata](package-inventory.json) and [data and model manifest](resources.json) accompany it.

For a future update, fetch each official repository into a separate audit checkout, verify the release tag, publication links and notices, then compare changes to scientific code, dependencies and external programs. Keep the old snapshot during the audit. In a review branch, replace the retained subset from the exact Git trees, preserve notices and update commit IDs in the verifier and scientific adapters. Use .local/upstream-LP and .local/upstream-VS for those audit checkouts. Update the release tag in the verifier when needed. Run the verifier with --audit to rebuild inventory and hashes. Inspect the diff. Run scripts/inventory.py after intentional package or fixture changes. Re-run paired redocking, enrichment, API, browser and isolated image checks. Investigate regressions and licensing changes before rollout. Never pull a moving branch at startup. Rollback uses the previous verified snapshot or direct Vina for individual molecules.

See [deployment](DEPLOYMENT.md) for the container stack. Keep an internal cache of approved images, wheels, npm tarballs and the pinned Webina checkout for disconnected rebuilding. The retained AdaptiveFlow source is sufficient without its upstream GitHub. The first installation still needs package and base-image sources and the separate Webina build. GPU docking, GNINA weights, commercial programs, upstream neural tranche prioritization, Enamine collections, large distributed campaigns and production cloud integrations remain outside this tested configuration.
