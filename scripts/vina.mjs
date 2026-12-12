// Node host for the upstream Webina WebAssembly build of AutoDock Vina.
import fs from "node:fs";
import { Worker, parentPort, isMainThread } from "node:worker_threads";
const dir = new URL("../.local/vendor/webina/src/Webina/", import.meta.url);
const script = new URL("vina.js", dir);
globalThis.self = globalThis;
if (!isMainThread) {
  globalThis.importScripts = () => {};
  globalThis.location = { href: script.href };
  globalThis.postMessage = (data) => parentPort.postMessage(data);
  await import(new URL("vina.worker.js", dir));
  parentPort.on("message", (data) => globalThis.onmessage({ data }));
} else {
  globalThis.Worker = class extends Worker {
    constructor() {
      super(new URL(import.meta.url));
      this.on("message", (data) => this.onmessage({ data }));
    }
  };
  const { default: init } = await import(script);
  const module = await init({
    wasmBinary: fs.readFileSync(new URL("vina.wasm", dir)),
    mainScriptUrlOrBlob: script.href,
    noInitialRun: true,
    print: console.log,
    printErr: console.error,
    onExit(code) {
      if (!code)
        fs.writeFileSync("poses.pdbqt", module.FS.readFile("/out.pdbqt"));
      process.exit(code);
    },
  });
  for (const file of ["receptor.pdbqt", "ligand.pdbqt"])
    module.FS.writeFile("/" + file, fs.readFileSync(file));
  module.callMain([
    "--receptor",
    "/receptor.pdbqt",
    "--ligand",
    "/ligand.pdbqt",
    "--out",
    "/out.pdbqt",
    "--cpu",
    "1",
    ...process.argv.slice(2),
  ]);
}
