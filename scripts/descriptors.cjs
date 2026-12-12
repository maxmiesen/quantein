const init = require("../web/node_modules/@rdkit/rdkit");
const fs = require("node:fs");
init().then((rdkit) => {
  const m = rdkit.get_mol(fs.readFileSync(0, "utf8"));
  if (!m || !m.is_valid()) throw Error("RDKit rejected this record");
  const desc = JSON.parse(m.get_descriptors());
  console.log(
    JSON.stringify({
      smiles: m.get_smiles(),
      mw: desc.amw,
      logp: desc.CrippenClogP,
      rdkit: rdkit.version(),
    }),
  );
  m.delete();
});
