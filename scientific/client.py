"""Small client for the authenticated Quantein API. Use a trusted self-hosted URL."""

from urllib.parse import urlparse
import re

import requests


def identifier(value):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value):
        raise ValueError("Invalid resource identifier.")
    return value


class Quantein:
    def __init__(self, base="http://127.0.0.1:3000/api", session=None):
        parsed = urlparse(base)
        if (
            not parsed.hostname
            or parsed.username
            or parsed.query
            or parsed.fragment
            or (
                parsed.scheme != "https"
                and not (
                    parsed.scheme == "http"
                    and parsed.hostname in {"127.0.0.1", "localhost", "::1", "testserver"}
                )
            )
        ):
            raise ValueError("Use local HTTP or a trusted HTTPS server.")
        self.base = base.rstrip("/")
        self.session = session or requests.Session()
        self.session.headers.update({"X-Quantein": "1"})

    def request(self, route, body=None, binary=False):
        method = "GET" if body is None else "POST"
        args = {"json": body} if body is not None else {}
        if isinstance(self.session, requests.Session):
            args.update(timeout=60, allow_redirects=False)
        res = self.session.request(method, self.base + "/" + route, **args)
        if 300 <= res.status_code < 400:
            raise ValueError("Unexpected API redirect.")
        res.raise_for_status()
        return res.content if binary else res.json()

    def start(self, username=None, password=None):
        return self.request(
            "session",
            {} if username is None else dict(mode="login", username=username, password=password),
        )

    def submit(self, pid, plan, *, approved, screen=None):
        if approved is not True:
            raise ValueError("Explicit run approval required.")
        project = self.request(
            f"projects/{identifier(pid)}/jobs", dict(approved=True, plan=plan, screen=screen)
        )
        return project["jobs"][0]["id"]

    def status(self, pid, jid):
        return self.request(f"projects/{identifier(pid)}/jobs/{identifier(jid)}")

    def results(self, pid, jid):
        return self.request(f"projects/{identifier(pid)}/jobs/{identifier(jid)}/results")

    def structure(self, pid, jid, sha):
        return self.request(
            f"projects/{identifier(pid)}/jobs/{identifier(jid)}/poses/{identifier(sha)}", binary=True
        )

    def cancel(self, pid, jid):
        return self.request(f"projects/{identifier(pid)}/cancel/{identifier(jid)}", {})
