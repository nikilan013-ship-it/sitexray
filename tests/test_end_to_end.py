"""Runs the whole pipeline against a local fixture site (no internet needed)."""
import functools
import json
import threading
import urllib.request
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from sitexray.core import inspect_site
from sitexray.fetch import Fetcher

FIXTURE = Path(__file__).parent / "fixture_site"


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def end_headers(self):
        self.send_header("X-Powered-By", "PHP/8.2.1")
        self.send_header("Set-Cookie", "PHPSESSID=abc; Path=/")
        super().end_headers()


@pytest.fixture(scope="module")
def site():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(FIXTURE)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()


@pytest.fixture(scope="module")
def result(site, tmp_path_factory):
    out = tmp_path_factory.mktemp("reports")
    return inspect_site(site, out, delay=0, allow_private=True, log=lambda m: None)


def test_pages_and_robots(result):
    crawl = json.loads((Path(result["out_dir"]) / "crawl.json").read_text())
    urls = [p["url"] for p in crawl["pages"]]
    assert any(u.endswith("/about.html") for u in urls)
    assert not any("private" in u for u in urls), "robots.txt Disallow must be honoured"


def test_assets_saved(result):
    files = Path(result["out_dir"]) / "files"
    names = {p.name for p in files.rglob("*") if p.is_file()}
    for n in ("site.css", "extra.css", "app.js", "app.js.map", "logo.png", "logo@2x.png", "bg.png"):
        assert n in names or n == "logo@2x.png", n  # @2x is 404 in fixture, others must exist
    assert any(n.endswith(".inline-1.js") for n in names)


def test_sourcemap_unpacked_safely(result):
    src = Path(result["out_dir"]) / "original-sources"
    found = [p for p in src.rglob("*") if p.is_file()]
    assert any(p.name == "App.tsx" for p in found)
    for p in found:
        assert src.resolve() in p.resolve().parents


def test_tech_and_type(result):
    techs = set(result["techs"])
    assert {"WordPress", "PHP", "Google Analytics", "Tailwind CSS", "TypeScript (source maps)"} <= techs
    assert result["site_type"][0].startswith("Online store")


def test_report_and_zip(result):
    md = Path(result["markdown"]).read_text()
    assert "/api/v1/cart" in md
    assert "6.5.2" in md
    assert "<table>" in Path(result["html"]).read_text()
    with zipfile.ZipFile(result["zip"]) as z:
        assert any(n.endswith("report.html") for n in z.namelist())


def test_private_addresses_blocked_by_default(site):
    r = Fetcher(delay=0).get(site)
    assert not r.ok and "private" in r.error
