"""Loopback HTTP server for the QUANTEIN research workspace."""
import argparse
import json
import logging
import re
from dataclasses import asdict, replace
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent
MAX_XYZ_BYTES = 64 * 1024
# JSON can encode a source character as a six-byte escape.
MAX_REQUEST_BYTES = MAX_XYZ_BYTES * 6 + 4096
ASSETS = {
    "/": ("index.html", "text/html"),
    "/styles.css": ("styles.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/geometry.js": ("geometry.js", "text/javascript"),
    "/interpretation.js": ("interpretation.js", "text/javascript"),
}
OPTIONAL_BACKENDS = {
    "pennylane": ("pennylane", "openfermion"),
    "qiskit": ("qiskit", "qiskit_nature"),
    "cudaq": ("cudaq", "openfermion"),
}
CLOUD_PACKAGES = {"ibm": "qiskit_ibm_runtime", "braket": "qiskit_braket_provider", "azure": "qdk"}


def workspace(*, hosted=False):
    from quantein import PRESETS

    return {
        "presets": [dict(asdict(molecule), preset=key) for key, molecule in PRESETS.items()],
        "backends": ["numpy", *(
            backend for backend, packages in OPTIONAL_BACKENDS.items()
            if all(find_spec(package) is not None for package in packages)
        )],
        "cloud_providers": [] if hosted else [
            provider for provider, package in CLOUD_PACKAGES.items() if find_spec(package) is not None
        ],
        "cuda_classical": not hosted and find_spec("cupy") is not None,
        "environment": "vercel" if hosted else "local",
    }


def molecule_from_input(payload):
    from quantein import PRESETS, Molecule

    if ("preset" in payload) == ("xyz" in payload):
        raise ValueError("Choose one bundled molecule or upload one XYZ geometry.")

    settings = payload.get("settings", {})
    if not isinstance(settings, dict) or set(settings) - {"basis", "charge", "multiplicity"}:
        raise ValueError("The molecule settings are invalid.")
    if "basis" in settings and (
        not isinstance(settings["basis"], str) or not 1 <= len(settings["basis"].strip()) <= 40
    ):
        raise ValueError("Enter a valid basis set name.")
    if any(type(settings[key]) is not int for key in ("charge", "multiplicity") if key in settings):
        raise ValueError("Charge and multiplicity must be integers.")

    if "preset" in payload:
        key = payload["preset"]
        if not isinstance(key, str) or key not in PRESETS:
            raise ValueError("Select a bundled molecule.")
        return replace(PRESETS[key], **settings)

    source = payload["xyz"]
    if not isinstance(source, dict):
        raise ValueError("Upload an XYZ file.")
    filename = source.get("filename")
    content = source.get("content")
    if (
        not isinstance(filename, str) or len(filename) > 255 or not filename.lower().endswith(".xyz")
        or not isinstance(content, str) or len(content.encode("utf-8")) > MAX_XYZ_BYTES
    ):
        raise ValueError("Choose an XYZ file up to 64 KB.")

    with TemporaryDirectory(prefix="quantein-xyz-") as folder:
        path = Path(folder) / "geometry.xyz"
        path.write_text(content, encoding="utf-8")
        try:
            molecule = Molecule.from_xyz(path, **settings)
        except ValueError as error:
            raise ValueError(str(error).replace(str(path), filename)) from error

    if len(molecule.atoms) > 500:
        raise ValueError("Upload a geometry with 500 atoms or fewer.")
    return replace(molecule, name=Path(filename).stem)


def preview(payload):
    return asdict(molecule_from_input(payload))


def benchmark(payload, *, hosted=False):
    from quantein import ActiveSpace, HardwareConfig, run_benchmark
    from quantein.simulators import BACKENDS

    molecule = molecule_from_input(payload)
    if hosted and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+*(),\-]*", molecule.basis):
        raise ValueError("Use a named basis set for hosted calculations.")
    backends = payload.get("backends")
    if not isinstance(backends, list) or not backends or any(backend not in BACKENDS for backend in backends):
        raise ValueError("Select one or more supported simulators.")

    space = payload.get("active_space")
    active_space = None
    if space is not None:
        if (
            not isinstance(space, dict) or space.keys() != {"electrons", "orbitals"}
            or any(type(count) is not int for count in space.values())
        ):
            raise ValueError("Enter both the active electrons and spatial orbitals.")
        active_space = ActiveSpace(**space)

    classical = payload.get("classical", "cpu")
    if classical not in ("cpu", "cuda"):
        raise ValueError("Select CPU or NVIDIA CUDA for exact diagonalization.")
    if hosted and (classical == "cuda" or "cudaq" in backends):
        raise ValueError("Use a private CUDA host for GPU execution.")

    requested = payload.get("hardware")
    hardware = None
    if requested is not None:
        if (
            not isinstance(requested, dict) or requested.keys() != {"provider", "device", "shots", "submit"}
            or type(requested["provider"]) is not str or type(requested["device"]) is not str
            or len(requested["device"]) > 255 or type(requested["shots"]) is not int
            or type(requested["submit"]) is not bool
        ):
            raise ValueError("Enter a cloud provider, device, and shot count.")
        hardware = HardwareConfig(**requested)
        if hosted and hardware.submit:
            raise PermissionError("Submit paid quantum jobs from the private Quantein runner.")

    report = run_benchmark(molecule, backends=backends, active_space=active_space, classical=classical, hardware=hardware)
    hartree_fock, reference, *simulators = report.results
    return {
        "reference_energy": reference.energy_hartree,
        "hf_energy": hartree_fock.energy_hartree,
        "qubits": report.qubits,
        "source": report.integral_source,
        "simulators": [
            {
                "backend": result.backend,
                "energy": result.energy_hartree,
                "error_hartree": abs(result.error_vs_fci_hartree),
                "status": "Converged" if result.converged else "Did not converge",
                "message": None if result.converged else result.optimizer_message,
            }
            for result in simulators
        ],
        "raw": asdict(report),
    }


class WorkspaceHandler(BaseHTTPRequestHandler):
    def valid_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in {f"localhost:{port}", f"127.0.0.1:{port}"}

    def send_content(self, status, content, media_type):
        self.send_response(status)
        self.send_header("Content-Type", f"{media_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(content)

    def send_json(self, status, payload):
        self.send_content(status, json.dumps(payload, allow_nan=False).encode(), "application/json")

    def do_GET(self):
        if not self.valid_host():
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Open the workspace on localhost."})
        elif self.path in ASSETS:
            name, media_type = ASSETS[self.path]
            self.send_content(HTTPStatus.OK, (ROOT / name).read_bytes(), media_type)
        elif self.path == "/api/workspace":
            self.handle_api(workspace)
        else:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Page not found."})

    def do_POST(self):
        if not self.valid_host():
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Open the workspace on localhost."})
            return
        handler = {"/api/preview": preview, "/api/benchmark": benchmark}.get(self.path)
        if handler is None:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Endpoint not found."})
            return
        self.handle_json_post(handler)

    def handle_json_post(self, handler):
        if self.headers.get_content_type() != "application/json":
            self.send_json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "Send the request as JSON."})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_REQUEST_BYTES:
                raise ValueError
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError
        except ValueError:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Send a valid JSON request within the upload limit."})
            return
        self.handle_api(handler, payload)

    def handle_api(self, handler, *args):
        try:
            result = handler(*args)
            self.send_json(HTTPStatus.OK, result)
        except ValueError as error:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except PermissionError as error:
            self.send_json(HTTPStatus.FORBIDDEN, {"error": str(error)})
        except (RuntimeError, ImportError) as error:
            self.send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(error)})
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            logging.exception("Quantein request failed")
            self.send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "The server could not complete the request."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), WorkspaceHandler) as server:
        print(f"QUANTEIN is running at http://localhost:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
