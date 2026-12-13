"""Polite HTTP fetching: robots.txt, rate limiting, size caps, private-network guard."""
from __future__ import annotations

import gzip
import ipaddress
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from dataclasses import dataclass, field

from . import __version__

USER_AGENT = f"SiteXray/{__version__} (open-source site analyzer; respects robots.txt)"


@dataclass
class Response:
    url: str
    status: int
    headers: dict[str, str]
    body: bytes
    content_type: str = ""
    error: str = ""
    set_cookies: list[str] = field(default_factory=list)
    truncated: bool = False

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and not self.error

    def text(self) -> str:
        charset = "utf-8"
        ct = self.headers.get("content-type", "")
        if "charset=" in ct:
            charset = ct.split("charset=")[-1].split(";")[0].strip() or "utf-8"
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


class BlockedHost(Exception):
    pass


def is_private_host(host: str) -> bool:
    """True if host resolves to a loopback, private, link-local or reserved address."""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return True
    return False


class Fetcher:
    def __init__(self, delay: float = 1.0, timeout: float = 20.0, max_bytes: int = 5_000_000,
                 respect_robots: bool = True, allow_private: bool = False):
        self.delay = delay
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.respect_robots = respect_robots
        self.allow_private = allow_private
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self._last: dict[str, float] = {}
        self.ctx = ssl.create_default_context()
        self.requests_made = 0

    # robots.txt -----------------------------------------------------------
    def robots_for(self, url: str) -> urllib.robotparser.RobotFileParser | None:
        p = urllib.parse.urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            r = self._raw_get(origin + "/robots.txt", check_robots=False)
            if r.status in (401, 403):
                rp.disallow_all = True
            elif r.ok:
                rp.parse(r.text().splitlines())
            else:
                rp.allow_all = True
            self._robots[origin] = rp
            cd = rp.crawl_delay(USER_AGENT) if r.ok else None
            if cd:
                self.delay = max(self.delay, float(cd))
        return self._robots[origin]

    def robots_text(self, url: str) -> str:
        p = urllib.parse.urlsplit(url)
        r = self._raw_get(f"{p.scheme}://{p.netloc}/robots.txt", check_robots=False)
        return r.text() if r.ok else ""

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        rp = self.robots_for(url)
        return rp is None or rp.can_fetch(USER_AGENT, url)

    # fetching -------------------------------------------------------------
    def get(self, url: str) -> Response:
        if not self.allowed(url):
            return Response(url, 0, {}, b"", error="blocked by robots.txt")
        return self._raw_get(url)

    def _wait(self, host: str) -> None:
        last = self._last.get(host)
        if last is not None:
            gap = time.monotonic() - last
            if gap < self.delay:
                time.sleep(self.delay - gap)
        self._last[host] = time.monotonic()

    def _raw_get(self, url: str, check_robots: bool = True) -> Response:
        p = urllib.parse.urlsplit(url)
        if p.scheme not in ("http", "https") or not p.hostname:
            return Response(url, 0, {}, b"", error="unsupported URL")
        if not self.allow_private and is_private_host(p.hostname):
            return Response(url, 0, {}, b"", error="private/local network address blocked")
        self._wait(p.hostname)
        req = urllib.request.Request(url, headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
            "Accept-Encoding": "gzip, deflate",
        })
        self.requests_made += 1
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self.ctx) as resp:
                body = resp.read(self.max_bytes + 1)
                status = resp.status
                final = resp.geturl()
                raw_headers = resp.headers
        except urllib.error.HTTPError as e:
            body = e.read(self.max_bytes + 1) if e.fp else b""
            status, final, raw_headers = e.code, url, e.headers
        except Exception as e:  # network errors, TLS, timeouts
            return Response(url, 0, {}, b"", error=f"{type(e).__name__}: {e}")
        # A redirect may land on a private address; re-check the final host.
        fh = urllib.parse.urlsplit(final).hostname or ""
        if not self.allow_private and fh != p.hostname and is_private_host(fh):
            return Response(url, 0, {}, b"", error="redirected to private address")
        headers = {k.lower(): v for k, v in raw_headers.items()}
        cookies = raw_headers.get_all("Set-Cookie") or []
        enc = headers.get("content-encoding", "")
        try:
            if enc == "gzip":
                body = gzip.decompress(body)
            elif enc == "deflate":
                body = zlib.decompress(body)
        except Exception:
            pass
        truncated = len(body) > self.max_bytes
        body = body[: self.max_bytes]
        r = Response(final, status, headers, body, headers.get("content-type", "").split(";")[0].strip(),
                     set_cookies=cookies)
        r.truncated = truncated
        return r
