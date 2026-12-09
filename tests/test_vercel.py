import io
import json
import unittest
from types import SimpleNamespace

from api.benchmark import handler as BenchmarkHandler
from api.preview import handler as PreviewHandler
from api.workspace import handler as CatalogHandler
from research_ui.server import WorkspaceHandler


class RequestSocket:
    def __init__(self, request: bytes):
        self.request = request
        self.response = bytearray()

    def makefile(self, *args):
        return io.BytesIO(self.request)

    def sendall(self, data: bytes):
        self.response.extend(data)


def call_handler(handler, path: str, payload: dict | None = None, host: str = "quantein.vercel.app"):
    method = "GET" if payload is None else "POST"
    headers = [f"{method} {path} HTTP/1.1", f"Host: {host}", "Connection: close"]
    body = b""
    if payload is not None:
        body = json.dumps(payload).encode()
        headers.extend(("Content-Type: application/json", f"Content-Length: {len(body)}"))
    socket = RequestSocket(("\r\n".join(headers) + "\r\n\r\n").encode() + body)
    handler(socket, ("127.0.0.1", 0), SimpleNamespace(server_port=8765))
    head, body = bytes(socket.response).split(b"\r\n\r\n", 1)
    return int(head.split()[1]), json.loads(body)


class HostedWorkspaceTests(unittest.TestCase):
    def test_workspace_exposes_hosted_capabilities(self):
        status, data = call_handler(CatalogHandler, "/api/workspace")
        self.assertEqual(status, 200)
        self.assertEqual(data["environment"], "vercel")
        self.assertIn("numpy", data["backends"])
        self.assertEqual(len(data["presets"]), 4)
        self.assertEqual(data["cloud_providers"], [])
        self.assertFalse(data["cuda_classical"])

    def test_preview_and_run_through_interface_routes(self):
        status, geometry = call_handler(PreviewHandler, "/api/preview", {
            "xyz": {"filename": "hydrogen.xyz", "content": "2\nH2\nH 0 0 0\nH 0 0 0.74\n"},
        })
        self.assertEqual(status, 200)
        self.assertEqual(geometry["name"], "hydrogen")
        self.assertEqual(geometry["atoms"][1], ["H", 0.0, 0.0, 0.74])

        status, data = call_handler(BenchmarkHandler, "/api/benchmark", {
            "preset": "h2", "backends": ["numpy"], "classical": "cpu",
            "settings": {"basis": "sto-3g", "charge": 0, "multiplicity": 1},
            "active_space": None, "hardware": None,
        })
        self.assertEqual(status, 200)
        self.assertAlmostEqual(data["reference_energy"], -1.1372759436, places=9)
        self.assertAlmostEqual(data["simulators"][0]["energy"], data["reference_energy"], places=8)

    def test_hosted_route_rejects_paid_submission_and_cuda(self):
        payload = {"preset": "h2", "backends": ["numpy"]}
        status, data = call_handler(BenchmarkHandler, "/api/benchmark", {
            **payload, "hardware": {"provider": "ibm", "device": "device", "shots": 100, "submit": True},
        })
        self.assertEqual(status, 403)
        self.assertIn("private", data["error"])

        status, _ = call_handler(BenchmarkHandler, "/api/benchmark", {**payload, "classical": "cuda"})
        self.assertEqual(status, 400)

    def test_local_route_still_checks_the_host(self):
        status, _ = call_handler(WorkspaceHandler, "/api/workspace")
        self.assertEqual(status, 403)
        status, data = call_handler(WorkspaceHandler, "/api/workspace", host="localhost:8765")
        self.assertEqual(status, 200)
        self.assertEqual(data["environment"], "local")
