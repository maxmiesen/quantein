import { existsSync, readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";

function run(executable, args) {
  execFileSync(executable, args, { stdio: "inherit" });
}
// Synchronize the Python backend and the locked browser tooling on first launch.
run("uv", ["sync", ...(existsSync("uv.lock") ? ["--locked"] : [])]);
run(".venv/bin/python", ["scripts/verify_sources.py"]);
if (
  !existsSync("web/node_modules/molstar/build/viewer/molstar.js") ||
  !existsSync("web/node_modules/@rdkit/rdkit")
)
  run("npm", ["ci", "--prefix", "web", "--no-fund", "--no-audit"]);
const folder = ".local/vendor/webina";
const rev = "4230729e7dad197b4c77912dffe30c8bcdd492ba";
if (!existsSync(folder)) {
  run("git", ["init", "-q", folder]);
  run("git", [
    "-C",
    folder,
    "fetch",
    "--depth",
    "1",
    "https://github.com/durrantlab/webina.git",
    rev,
  ]);
  run("git", ["-C", folder, "checkout", "--detach", "FETCH_HEAD"]);
}
for (const line of readFileSync("scripts/webina.lock", "utf8")
  .trim()
  .split("\n")) {
  const [sha, path] = line.split(/\s+/);
  if (
    createHash("sha256")
      .update(readFileSync(folder + "/src/" + path))
      .digest("hex") !== sha
  )
    throw Error("Webina verification failed for " + path);
}
