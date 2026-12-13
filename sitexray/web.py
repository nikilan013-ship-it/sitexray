"""Tiny one-click web page (standard library only, works on Android/Termux too)."""
from __future__ import annotations

import json
import threading
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .core import inspect_site

STATIC = Path(__file__).parent / "static"
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()


def _run_job(job_id: str, url: str, out_root: str, opts: dict) -> None:
    job = JOBS[job_id]

    def log(msg: str) -> None:
        with LOCK:
            job["log"].append(msg)
            job["log"] = job["log"][-200:]

    try:
        job["result"] = inspect_site(url, out_root, log=log, **opts)
        job["state"] = "done" if job["result"]["pages"] else "failed"
    except Exception as e:  # surface any crash to the page
        log(f"Error: {type(e).__name__}: {e}")
        job["state"] = "failed"


def make_handler(out_root: str, allow_private: bool):
    root = Path(out_root).resolve()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj).encode(), "application/json")

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            if self.path.startswith("/api/job/"):
                job = JOBS.get(self.path.rsplit("/", 1)[-1])
                if not job:
                    return self._json({"error": "unknown job"}, 404)
                with LOCK:
                    data = {"state": job["state"], "log": job["log"][-30:]}
                r = job.get("result")
                if r:
                    name = Path(r["out_dir"]).name
                    data.update(site_type=r["site_type"], techs=r["techs"], pages=r["pages"], files=r["files"],
                                report=f"/files/{name}/report.html", markdown=f"/files/{name}/report.md",
                                zip=f"/files/{name}.zip")
                return self._json(data)
            if self.path.startswith("/files/"):
                rel = self.path[len("/files/"):].split("?")[0]
                target = (root / rel).resolve()
                if root not in target.parents or not target.is_file():
                    return self._send(404, b"not found", "text/plain")
                ctype = {".html": "text/html; charset=utf-8", ".md": "text/markdown; charset=utf-8",
                         ".zip": "application/zip"}.get(target.suffix, "application/octet-stream")
                extra = {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:"}
                if target.suffix == ".zip":
                    extra["Content-Disposition"] = f'attachment; filename="{target.name}"'
                if target.suffix not in (".html", ".md", ".zip"):
                    extra["Content-Disposition"] = "attachment"
                return self._send(200, target.read_bytes(), ctype, extra)
            self._send(404, b"not found", "text/plain")

        def do_POST(self):
            if self.path != "/api/scan":
                return self._send(404, b"not found", "text/plain")
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0) or b"{}")
            except json.JSONDecodeError:
                return self._json({"error": "bad JSON"}, 400)
            url = str(body.get("url", "")).strip()
            if not url:
                return self._json({"error": "enter a website address"}, 400)
            opts = {"max_pages": max(1, min(int(body.get("max_pages", 25)), 200)),
                    "include_media": bool(body.get("include_media", True)),
                    "allow_private": allow_private}
            job_id = uuid.uuid4().hex[:12]
            JOBS[job_id] = {"state": "running", "log": [f"Starting {url}"], "result": None}
            threading.Thread(target=_run_job, args=(job_id, url, str(root), opts), daemon=True).start()
            self._json({"job": job_id})

    return H


def serve(host: str = "127.0.0.1", port: int = 8765, out_root: str = "reports", open_browser: bool = True,
          allow_private: bool = False) -> None:
    Path(out_root).mkdir(parents=True, exist_ok=True)
    httpd = ThreadingHTTPServer((host, port), make_handler(out_root, allow_private))
    url = f"http://{'127.0.0.1' if host in ('0.0.0.0', '') else host}:{port}/"
    print(f"SiteXray is running at {url}  (Ctrl+C to stop)")
    if host == "0.0.0.0":
        print("Open it from your phone with this computer's Wi-Fi IP address and the same port.")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
