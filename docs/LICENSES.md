# Third-party software and data inventory

This inventory records the direct integrations and material distribution constraints. It is not a complete transitive license audit or commercial clearance. Retain the upstream notices for the exact versions you ship and review the licenses of bundled native libraries. The repository does not grant a new license for Quantein itself.

| Component | Terms and use |
|---|---|
| [AutoDock Vina](https://github.com/ccsb-scripps/AutoDock-Vina) and [Webina](https://github.com/durrantlab/webina/tree/4230729e7dad197b4c77912dffe30c8bcdd492ba) | Apache 2.0. The Webina 1.0.5 JS/WASM runtime reports Vina 1.2.3. Fetch pinned artifacts with checksums. Preserve notices and mark changes. Cite the Vina and Webina papers for published use. |
| [Open Babel](https://openbabel.org/docs/Installation/license.html) | GPL terms. The separately invoked optional converter comes from Webina's pdbqt_convert directory with its own license. The container copies that directory. Review corresponding-source and redistribution duties for the exact WASM build before shipping any image, or omit the optional converter. |
| [Meeko](https://github.com/forlilab/Meeko) | LGPL 2.1. Installed 0.8.0, invoked via CLI. Keep the library replaceable and meet applicable redistribution and modification requirements. |
| [RDKit](https://github.com/rdkit/rdkit/blob/master/license.txt) | BSD 3-Clause. Python and MinimalLib WASM, version 2026.09.3. Retain notices and check bundled libraries. |
| [Biopython](https://biopython.org/wiki/License) | Biopython License, portions also under BSD 3-Clause. Sequence conversion with 1.86. |
| [PoseBusters](https://github.com/maabuu/posebusters/blob/main/LICENSE) | Installed 0.6.5 contains an MIT license file. Keep the notice. Used in dock mode. |
| [GNINA](https://github.com/gnina/gnina#license) | Upstream describes GPL and Apache licensing and requires removing Open Babel references for an Apache-only build. [GNINA Torch](https://github.com/RMeli/gnina-torch) includes training and pretrained model information. Rights for a specific redistributable weight bundle and all linked components have not been established. No binary or weights are distributed or enabled. |
| [Qwen3 4B Instruct 2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) and [Ollama](https://github.com/ollama/ollama) | The model card lists Apache 2.0. Ollama is MIT. The [Ollama tag](https://ollama.com/library/qwen3:4b-instruct) is opt-in. Check the downloaded artifact's digest and notices before redistribution. No weights are bundled. |
| [Mol*](https://github.com/molstar/molstar/blob/master/LICENSE) | MIT, served locally from the installed npm distribution. |
| Next.js, React, Tailwind CSS, shadcn/ui conventions, clsx, class-variance-authority | MIT or permissive licenses. The button is local React source using CVA. Lucide uses ISC with inherited MIT material. Inter uses SIL OFL 1.1. |
| FastAPI, Pydantic, Starlette, Uvicorn, requests, NumPy, SciPy, pandas | MIT, BSD or Apache 2.0. Check native bundled components in the Python wheels, including numerical libraries. |
| Gemmi 0.7.5 | MPL 2.0. Preserve notices and meet source availability requirements for covered files. |
| PostgreSQL, psycopg, Valkey, redis-py | PostgreSQL License, psycopg wheel metadata lists LGPL 3.0 only, Valkey BSD 3-Clause, redis-py MIT. Valkey is the Compose broker. Review the binary psycopg wheel's dependencies. |
| pytest, Vitest, Playwright | MIT, MIT and Apache 2.0 respectively. Development tools only. Browser binaries have separate terms. |

## Public research data

- [RCSB usage policies](https://www.rcsb.org/pages/policies) place PDB archive files under CC0. Cite [PDB 181L](https://www.rcsb.org/structure/181L) and the primary authors. [RCSB search](https://search.rcsb.org/) and [data API](https://data.rcsb.org/) resources outside archive files may have additional conditions.
- [UniProt](https://www.uniprot.org/help/license) uses CC BY 4.0 for covered data. Preserve accession, source and attribution. [REST interface](https://www.uniprot.org/help/api).
- [PubChem PUG REST](https://pubchem.ncbi.nlm.nih.gov/docs/pug-rest) records aggregate multiple contributors. Review individual depositor rights and [PubChem data-source information](https://pubchem.ncbi.nlm.nih.gov/sources/) before downstream use or redistribution.
- [ChEMBL web services](https://www.ebi.ac.uk/chembl/api/data/docs) provide data under [CC BY-SA 3.0](https://www.ebi.ac.uk/chembl/). Retain attribution, indicate changes and review share-alike obligations for any published adaptations. Raw assay records may reference third-party documents with separate rights.

The adapters retain source URLs where available. Users and operators are responsible for attribution and dissemination decisions. The automatic export is a private research archive and does not confer rights to publish its contents.

## AdaptiveFlow review

Read [LICENSE-NOTES](../LICENSE-NOTES) before external delivery. The [file manifest](../third_party/adaptiveflow/manifest.json) records versions and the disabled upstream registrations. The [package inventory](package-inventory.json) includes declarations from the installed Python environment and web lock, including development dependencies. Review the actual notices and any linked binary components in the target image. Package metadata alone cannot establish compatibility.

| Dependency | Reviewed scope |
|---|---|
| [AdaptiveFlow-VS](https://github.com/QuantumAI4Bio/AdaptiveFlow-VS/tree/e1f09e04a1f3026655f38e36bd1edf423b0d61d6) | Repository GPLv2, runner GPLv2 or later. Selector uses repository terms pending clarification. |
| [AdaptiveFlow-LP](https://github.com/QuantumAI4Bio/AdaptiveFlow-LP/tree/b201c28d48fbaec75b6610fe403cfabeaaf6495d) | Repository GPLv2, runner GPLv3 or later. Preserve both grants and consult upstream before redistribution. |
| boto3, botocore, pyarrow, selfies | Installed distributions declare Apache 2.0. Retain notices and review bundled components. Upstream imports the AWS SDK. The integration uses local files. |
| func-timeout 4.3.5 | Installed package declares LGPLv2. Retain license, source and relinking or replacement rights for distribution. |
| IPython and pandas | BSD 3-Clause. The selector imports IPython display and reads local Parquet with pyarrow. |
| RCSB [3PTB](https://www.rcsb.org/structure/3PTB), [4W53](https://www.rcsb.org/structure/4W53) | Archive coordinates under [CC0](https://www.rcsb.org/pages/policies). Attribute entries and cite primary depositors when publishing. |
| [L99A study](https://pmc.ncbi.nlm.nih.gov/articles/PMC3145410/) | Twelve individually encoded SMILES and factual classifications from Table 4 for validation. No article, full table or third-party screening library bundled. No general open license inferred for the paper or other collections. |
| External libraries, models and engines | The [paper](https://doi.org/10.1038/s41587-026-03217-x) identifies Enamine as the attribution source for raw REAL Space SMILES under CC BY. Verify the exact terms for prepared databases, weights and each executable individually. No Enamine data, vendor tools/bin executables, learned selector weights or commercial licenses are included. |

The [model and data manifest](resources.json) records omitted resources explicitly. The full local acquisition clones are for audit only and are excluded from Git and Docker build contexts.
