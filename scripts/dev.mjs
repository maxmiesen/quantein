if (process.argv.includes("--setup-only")) process.exit(0);
if (process.argv.includes("--public-test")) {
  await import("../tests/public.mjs");
  process.exit(process.exitCode || 0);
}
import { spawn } from "node:child_process";
if (process.argv.includes("--check")) {
  await import("../tests/browser.mjs");
  process.exit(0);
}
const api = spawn(
  ".venv/bin/python",
  [
    "-m",
    "uvicorn",
    "server.api:app",
    "--host",
    "127.0.0.1",
    "--port",
    "8765",
    "--reload",
    "--reload-dir",
    "server",
  ],
  { stdio: "inherit", env: { ...process.env, PYTHONUNBUFFERED: "1" } },
);
const ui = spawn(
  "npm",
  ["--prefix", "web", "run", "dev", "--", "--port", process.env.PORT || "3000"],
  { stdio: "inherit", env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1" } },
);
function stop() {
  api.kill();
  ui.kill();
}
process.on("SIGINT", stop);
process.on("SIGTERM", stop);
api.on("exit", stop);
ui.on("exit", stop);
