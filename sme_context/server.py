"""Loopback search and persistent processing UI. Graph curation uses the CLI."""
from __future__ import annotations

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from urllib.parse import parse_qs, urlsplit

from .context import bundle
from .store import Store
from .jobs import JobManager, list_jobs, events


def allowed_request(host, origin, port):
    allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
    return host in allowed and (not origin or origin in {"http://" + h for h in allowed})


def allowed_mutation(host, origin, supplied_token, expected_token, port):
    return allowed_request(host, origin, port) and secrets.compare_digest(supplied_token or "", expected_token)


def dispatch(directory, target):
    parsed = urlsplit(target)
    params = parse_qs(parsed.query)
    def one(key, default=None):
        return params.get(key, [default])[0]
    with Store(directory) as store:
        if parsed.path == "/api/status":
            return store.status()
        if parsed.path == "/api/roots":
            return store.roots()
        if parsed.path == "/api/entities":
            return [dict(r) for r in store.db.execute("SELECT * FROM entities ORDER BY label LIMIT 500")]
        if parsed.path == "/api/files":
            return store.documents(one("status"), int(one("limit", "100")), int(one("offset", "0")))
        if parsed.path == "/api/jobs":
            return list_jobs(store)
        if parsed.path == "/api/jobs/events":
            return events(store, one("id", ""), int(one("after", "0")))
        if parsed.path == "/api/passage":
            return store.passage(one("id", "")) or {"error": "No current passage"}
        if parsed.path == "/api/graph":
            return store.graph(one("entity", ""), int(one("hops", "1")), one("as_of"), one("proposed") == "true")
        if parsed.path in {"/api/search", "/api/bundle"}:
            query = one("q", "")
            if len(query) > 2000:
                raise ValueError("Question exceeds 2,000 characters")
            hits = store.search(query, int(one("limit", "8")), one("root"))
            return bundle(store, query, hits, char_budget=int(one("budget", "18000")), root=one("root")) if parsed.path == "/api/bundle" else hits
        raise ValueError("Unknown API path")


def serve(directory, port=8765):
    if not 1024 <= port <= 65535:
        raise ValueError("Use an unprivileged local port, 1024–65535")
    with Store(directory):
        pass
    token = secrets.token_urlsafe(32)
    manager = None
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if not allowed_request(self.headers.get("Host"), self.headers.get("Origin"), port):
                self.send_error(403, "Loopback, same-origin requests only")
                return
            try:
                if self.path == "/":
                    body = files("sme_context").joinpath("web.html").read_text(encoding="utf-8").replace("__SME_CSRF_TOKEN__", token).encode()
                    kind = "text/html; charset=utf-8"
                else:
                    body = json.dumps(dispatch(directory, self.path), ensure_ascii=False).encode()
                    kind = "application/json; charset=utf-8"
                self.send_response(200)
            except (ValueError, RuntimeError, OSError) as exc:
                body, kind = json.dumps({"error": str(exc)}).encode(), "application/json"
                self.send_response(400)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if not allowed_mutation(self.headers.get("Host"), self.headers.get("Origin"), self.headers.get("X-SME-Token"), token, port):
                self.send_error(403, "Same-origin processing token required")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 8192 or self.headers.get_content_type() != "application/json":
                    raise ValueError("Use a JSON request of at most 8192 bytes")
                payload = json.loads(self.rfile.read(length))
                if self.path == "/api/jobs":
                    result = manager.create(payload["directory"], payload.get("label"), payload.get("prune", False), payload.get("verify_hashes", False))
                else:
                    parts = self.path.split("/")
                    if len(parts) != 5 or parts[1:3] != ["api", "jobs"]:
                        raise ValueError("Unknown processing action")
                    result = manager.control(parts[3], parts[4])
                status = 200
            except (ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
                result, status = {"error": str(exc)}, 400
            body = json.dumps(result).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    try:
        manager = JobManager(directory)
        print(f"SME library: http://127.0.0.1:{port} (processing UI; Ctrl-C to pause active work and stop)", flush=True)
        server.serve_forever()
    finally:
        if manager:
            manager.close()
        server.server_close()
