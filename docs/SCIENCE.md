# Methods and validation

The current default route and its three paired redocking tests are documented in [AdaptiveFlow validation](ADAPTIVEFLOW.md). The measurements below describe the original direct Vina control.

## Experimental reference

The sample uses [181L](https://www.rcsb.org/structure/181L), a 1.80 Å X-ray structure of T4 lysozyme with benzene. The publication is [Morton and Matthews, Biochemistry 1995](https://doi.org/10.1021/bi00027a007). The file under `server/data` is the [RCSB PDB entry](https://files.rcsb.org/download/181L.pdb) with fixed-width whitespace normalized. The first model contains 1,289 ATOM records and 162 observed amino acids. BNZ A400 supplies the six experimental carbon coordinates. The isolated test ligands are idealized independent rings with 1.397 Å sides. Toluene has a methyl carbon at x = 2.90 Å. The separate 4W53 regression fixture has a toluene reference in its own receptor frame.

The known-site experiment discloses the binding region. The box is a 12 Å cube at (26.911, 6.126, 4.179) Å, seed 41, effort 2, up to four modes. Repeating it with the same parameters tests known-site pose recovery. It does not test blind cavity discovery, enrichment or therapeutic efficacy.

## Measured local run

The table comes from the exported Playwright run, with both candidates selected and Meeko preparation. Darwin arm64, Python 3.12.16, Node 26.4.0, NumPy 2.5.5 and one CPU per engine. Duration includes preparation, docking and validation inside the compute function. Peak RSS is the greater of the worker and its largest child, so it is not total concurrent memory. Wall time varies by system.

| Ligand | Method | Poses | Top model score | Top heavy-atom RMSD to crystal | Seconds | Peak MiB |
|---|---|---:|---:|---:|---:|---:|
| Benzene | AutoDock Vina 1.2.3 | 4 | −5.453 kcal/mol | 0.9150 Å | 2.1094 | 433.0 |
| Benzene | Rigid search 1.0 | 4 | −56.8513 shape units | 1.5405 Å | 0.4098 | 123.9 |
| Toluene | AutoDock Vina 1.2.3 | 3 | −6.260 kcal/mol | — | 2.0625 | 436.7 |
| Toluene | Rigid search 1.0 | 4 | −62.5710 shape units | — | 0.3936 | 124.6 |

There were zero failures in these four attempts. PoseBusters reported no failed checks across these 15 poses. Water and cofactor tests have limited meaning because the inputs exclude them. Top poses differed by 0.7477 Å for benzene and 0.7037 Å for toluene. One reference cannot support accuracy rankings. These are local measurements, separate from published results.

An earlier Open Babel preparation yielded a benzene Vina score of −5.465 kcal/mol and 0.9443 Å RMSD. Different preparation and search outcomes can change the pose count. The separate live API check retrieved 181L, UniProt P00720, PubChem CID 241 and ChEMBL CHEMBL25. The freshly downloaded PubChem 3D conformer yielded two Vina poses and three rigid poses at a three-mode cap. The top scores were −5.459 kcal/mol and −57.90009 shape units respectively. These inputs differ from the bundled ligand, so the application omits the reference RMSD there. The live ChEMBL lookup retrieved 20 activity records and prepared a 3D aspirin conformer. No aspirin docking was used in the benchmark.

## Preparation and interpretation

- Biopython maps observed alpha-carbon residues to one-letter sequences. Missing residues are omitted. A UniProt sequence can differ from the observed chain. Only legacy PDB is accepted. Use first model, ATOM records, alternate locations blank or A. Waters, ions, HETATM cofactors and covalent adducts are excluded. Reject these assumptions for systems where the removed components matter.
- RDKit validates one connected molecule, computes canonical SMILES, molecular weight and calculated logP, and rejects exact canonical duplicates. The general importer expects a supplied 3D conformer for docking. 2D uploads are view-only. For 2D ChEMBL records the server attempts ETKDGv3 embedding with seed 41 and preserves the source. The first 20 reported activities may involve unrelated assays and targets. Review target, units, relation and assay identity before comparing.
- The default Meeko 0.8.0 adapter uses receptor templates with standard amino acids and RDKit-added ligand hydrogen positions. Review ionization, tautomers, missing residues, stereochemistry and bond orders. No pH or tautomer ensemble is generated. Meeko 0.7.1 failed during receptor hydrogen handling on this system. The optional Open Babel adapter uses the Webina build with pH 7.4 and compiled residue defaults. Inspect preparation logs.
- Cavity search samples a 2 Å grid, filters nearest heavy-atom distances to 3.2–5.8 Å, and scores geometric enclosure and local density within 9 Å. It retains up to four centers separated by over 7 Å. This is an in-house heuristic. Large structures require a manual box. Manual centers average atoms of selected residues. The sample search returned its first center at (27.011, 6.520, 4.575) Å.
- Vina uses Webina's compiled AutoDock Vina engine with one CPU. PDBQT atom mapping is checked against input geometry. The independent NumPy baseline samples rigid rotations and translations and refines the best 12 seeds with shrinking stochastic steps. For surface gap g in Å the minimized term is `6 min(g,0)^2 − exp(−((g−0.35)/0.75)^2)`, summed over nearby heavy-atom pairs. It ignores torsional relaxation, electrostatics, solvent and entropy, and rewards contact area. Shape units have no energy interpretation. The effort parameter controls different search budgets across engines.
- The application never averages these scores. Vina and rigid search minimize their respective objectives. GNINA would maximize CNNscore. Ranking candidates by top score within one method is exploratory and can favor size. Do not use agreement alone to infer binding.
- Distances and RMSD are calculated in the receptor coordinate frame, without superposing the ligands. The built-in benzene test minimizes over the 12 automorphisms of its ring. Other overlays use input atom order, which can overestimate differences for symmetric molecules. The toluene comparison has this limitation.
- PoseBusters uses the dock profile. Check booleans and missing checks in the manifest. Additional geometric flags count interatomic distances below 70% of summed van der Waals radii, nonbonded internal distances under 1.4 Å, heavy bonds outside 0.9–2.3 Å and bond changes over 0.18 Å. Contacts within 4.5 Å are proximity observations. These are incomplete physical screens. The two check sets may flag the same underlying problem.

## Reproduction

Run the sample with the settings above or use `tests/test_workspace.py::test_actual_redocking_and_export` for benzene only. The application records input hashes, explicit parameters, raw engine files, preparation logs where applicable, pose SDF files, PoseBusters output, versions and resource measurements. Retain the project source and lockfiles with the exported ZIP. Equality to the last decimal is not guaranteed across platforms. No automatic accuracy claim is made.
