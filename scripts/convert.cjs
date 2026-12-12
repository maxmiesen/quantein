// Local Open Babel conversion in a separate process. No paths or options from molecular files.
console.log = console.error;
const fs = require("node:fs");
const dir = __dirname + "/../.local/vendor/webina/src/pdbqt_convert/";
const init = require(dir + "openbabel.js");
const ob = init({
  wasmBinary: fs.readFileSync(dir + "openbabel.wasm"),
  print: console.error,
});
ob.then(() => {
  const conv = new ob.ObConversionWrapper();
  const mol = new ob.OBMol();
  const protein = process.argv[2] === "protein";
  conv.setInFormat("", protein ? "pdb" : "sdf");
  conv.readString(mol, fs.readFileSync(0, "utf8"));
  if (!mol.NumAtoms()) throw Error("No atoms in structure");
  mol.AddHydrogensWithParam(false, true, 7.4);
  if (protein) conv.addOption("r", ob.ObConversion_Option_type.OUTOPTIONS, "");
  conv.setOutFormat("", "pdbqt");
  process.stdout.write(conv.writeString(mol, false));
  conv.delete();
  mol.delete();
});
