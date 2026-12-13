"""Crawl a site's public pages and save every front-end file it references."""
from __future__ import annotations

import hashlib
import json
import posixpath
import re
import urllib.parse
from collections import deque
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable

from .fetch import Fetcher, Response

ASSET_EXT = {".css", ".js", ".mjs", ".map", ".json", ".webmanifest", ".svg", ".png", ".jpg", ".jpeg",
             ".gif", ".webp", ".avif", ".ico", ".woff", ".woff2", ".ttf", ".otf", ".eot", ".txt", ".xml"}
PAGE_SKIP_EXT = {".pdf", ".zip", ".mp4", ".mp3", ".webm", ".mov", ".exe", ".dmg", ".apk", ".gz", ".rar",
                 ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx"} | ASSET_EXT


@dataclass
class Page:
    url: str
    status: int
    title: str = ""
    description: str = ""
    headers: dict = field(default_factory=dict)
    html: str = ""
    links: list = field(default_factory=list)
    forms: list = field(default_factory=list)
    meta: dict = field(default_factory=dict)
    jsonld_types: list = field(default_factory=list)
    inline_scripts: list = field(default_factory=list)
    saved_as: str = ""


@dataclass
class Asset:
    url: str
    kind: str
    status: int
    size: int
    content_type: str
    saved_as: str = ""
    error: str = ""


@dataclass
class CrawlResult:
    start_url: str
    pages: list = field(default_factory=list)
    assets: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    external_links: set = field(default_factory=set)
    external_hosts: set = field(default_factory=set)
    cookies: list = field(default_factory=list)
    robots_txt: str = ""
    sitemap_urls: list = field(default_factory=list)
    source_files: list = field(default_factory=list)  # recovered from source maps
    out_dir: str = ""


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links, self.scripts, self.styles, self.images, self.others = [], [], [], [], []
        self.iframes, self.forms, self.inline_scripts, self.jsonld = [], [], [], []
        self.meta: dict[str, str] = {}
        self.title = ""
        self._in_title = False
        self._script_buf: list[str] | None = None
        self._script_type = ""
        self._form = None
        self.inline_styles: list[str] = []
        self._in_style = False
        self.html_attrs: dict[str, str] = {}

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "html":
            self.html_attrs = a
        elif tag == "title":
            self._in_title = True
        elif tag == "a" and a.get("href"):
            self.links.append(a["href"])
        elif tag == "script":
            if a.get("src"):
                self.scripts.append(a["src"])
            self._script_buf = []
            self._script_type = a.get("type", "")
        elif tag == "link" and a.get("href"):
            rel = a.get("rel", "").lower()
            if "stylesheet" in rel:
                self.styles.append(a["href"])
            elif any(r in rel for r in ("icon", "manifest", "preload", "modulepreload", "prefetch", "apple-touch")):
                self.others.append(a["href"])
            elif "canonical" in rel:
                self.links.append(a["href"])
        elif tag in ("img", "source", "video", "audio", "input"):
            for key in ("src", "poster", "data-src"):
                if a.get(key):
                    self.images.append(a[key])
            for key in ("srcset", "data-srcset"):
                if a.get(key):
                    self.images += [p.strip().split(" ")[0] for p in a[key].split(",") if p.strip()]
        elif tag == "iframe" and a.get("src"):
            self.iframes.append(a["src"])
        elif tag == "meta":
            k = a.get("name") or a.get("property") or a.get("http-equiv")
            if k:
                self.meta[k.lower()] = a.get("content", "")
        elif tag == "form":
            self._form = {"action": a.get("action", ""), "method": a.get("method", "get").lower(), "fields": []}
        elif tag in ("input", "select", "textarea") and self._form is not None:
            self._form["fields"].append({"name": a.get("name", ""), "type": a.get("type", tag)})
        elif tag == "style":
            self._in_style = True
        if a.get("style") and "url(" in a["style"]:
            self.inline_styles.append(a["style"])

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._script_buf is not None:
            code = "".join(self._script_buf).strip()
            if code:
                if "ld+json" in self._script_type:
                    self.jsonld.append(code)
                else:
                    self.inline_scripts.append((self._script_type, code))
            self._script_buf = None
        elif tag == "form" and self._form is not None:
            self.forms.append(self._form)
            self._form = None
        elif tag == "style":
            self._in_style = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._script_buf is not None:
            self._script_buf.append(data)
        if self._in_style:
            self.inline_styles.append(data)


CSS_URL = re.compile(r"""url\(\s*['"]?([^'")]+)['"]?\s*\)|@import\s+['"]([^'"]+)['"]""")
SOURCEMAP = re.compile(r"[#@]\s*sourceMappingURL=([^\s'\"*]+)")


def _norm(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((p.scheme, p.netloc.lower(), p.path or "/", p.query, ""))


def _local_path(url: str, default_ext: str = "") -> str:
    """Map a URL to a safe relative path inside the output folder."""
    p = urllib.parse.urlsplit(url)
    path = urllib.parse.unquote(p.path)
    if path.endswith("/") or not path:
        path += "index.html" if default_ext == ".html" else "index" + default_ext
    parts = [re.sub(r"[^\w.\-@+]", "_", s)[:120] for s in path.split("/") if s not in ("", ".", "..")]
    if not parts:
        parts = ["index" + default_ext]
    root, ext = posixpath.splitext(parts[-1])
    if p.query:
        root += "_" + hashlib.sha1(p.query.encode()).hexdigest()[:8]
    if default_ext and ext.lower() not in (default_ext, ".htm") and default_ext == ".html":
        ext = ext + ".html" if ext else ".html"
    elif not ext and default_ext:
        ext = default_ext
    parts[-1] = root + ext
    host = re.sub(r"[^\w.\-]", "_", p.netloc)
    return "/".join([host] + parts)


def _same_site(host: str, base_host: str) -> bool:
    strip = lambda h: h[4:] if h.startswith("www.") else h
    return strip(host) == strip(base_host)


class Crawler:
    def __init__(self, start_url: str, out_dir: Path, fetcher: Fetcher, max_pages: int = 25,
                 max_assets: int = 400, include_media: bool = True, follow_sourcemaps: bool = True,
                 log: Callable[[str], None] = print):
        if "://" not in start_url:
            start_url = "https://" + start_url
        self.start_url = _norm(start_url)
        self.base_host = urllib.parse.urlsplit(self.start_url).hostname or ""
        self.out = Path(out_dir)
        self.files = self.out / "files"
        self.f = fetcher
        self.max_pages = max_pages
        self.max_assets = max_assets
        self.include_media = include_media
        self.follow_sourcemaps = follow_sourcemaps
        self.log = log
        self.res = CrawlResult(self.start_url, out_dir=str(self.out))
        self._seen_assets: set[str] = set()

    # helpers ---------------------------------------------------------------
    def _save(self, rel: str, data: bytes) -> str:
        dest = self.files / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_dir():
            dest = dest / "index"
        dest.write_bytes(data)
        return str(dest.relative_to(self.out))

    def _is_internal(self, url: str) -> bool:
        return _same_site(urllib.parse.urlsplit(url).hostname or "", self.base_host)

    # main -----------------------------------------------------------------
    def run(self) -> CrawlResult:
        self.files.mkdir(parents=True, exist_ok=True)
        self.log(f"Checking robots.txt for {self.base_host}")
        self.res.robots_txt = self.f.robots_text(self.start_url)
        for line in self.res.robots_txt.splitlines():
            if line.lower().startswith("sitemap:"):
                self.res.sitemap_urls.append(line.split(":", 1)[1].strip())
        queue: deque[str] = deque([self.start_url])
        seen = {self.start_url}
        asset_queue: deque[tuple[str, str]] = deque()

        while queue and len(self.res.pages) < self.max_pages:
            url = queue.popleft()
            self.log(f"Page {len(self.res.pages) + 1}/{self.max_pages}: {url}")
            r = self.f.get(url)
            if r.error and not r.body:
                self.res.skipped.append((url, r.error))
                continue
            if r.set_cookies:
                self.res.cookies += [c.split("=")[0].strip() for c in r.set_cookies]
            if "html" not in r.content_type and r.content_type:
                self._record_asset(url, "other", r)
                continue
            page = self._parse_page(r)
            self.res.pages.append(page)
            for kind, link in page.meta.pop("_assets", []):
                if link not in self._seen_assets:
                    self._seen_assets.add(link)
                    asset_queue.append((kind, link))
            for link in page.links:
                p = urllib.parse.urlsplit(link)
                if not self._is_internal(link):
                    self.res.external_links.add(link)
                    continue
                ext = posixpath.splitext(p.path)[1].lower()
                n = _norm(link)
                if ext in PAGE_SKIP_EXT or n in seen:
                    continue
                seen.add(n)
                queue.append(n)

        # Assets: CSS can pull in fonts/images; JS can point to source maps.
        while asset_queue and len([a for a in self.res.assets]) < self.max_assets:
            kind, url = asset_queue.popleft()
            if kind == "media" and not self.include_media:
                continue
            r = self.f.get(url)
            asset = self._record_asset(url, kind, r)
            if not r.ok or not r.body:
                continue
            if kind == "css" or asset.content_type == "text/css":
                for m in CSS_URL.finditer(r.text()):
                    ref = (m.group(1) or m.group(2) or "").strip()
                    if not ref or ref.startswith("data:"):
                        continue
                    full = urllib.parse.urljoin(r.url, ref)
                    k = "css" if m.group(2) or full.split("?")[0].endswith(".css") else "media"
                    if full not in self._seen_assets:
                        self._seen_assets.add(full)
                        asset_queue.append((k, full))
            if self.follow_sourcemaps and (kind in ("js", "css")):
                tail = r.body[-2000:].decode("utf-8", "replace")
                m = SOURCEMAP.search(tail) or (SOURCEMAP.search(r.headers.get("sourcemap", "")) if r.headers.get("sourcemap") else None)
                ref = m.group(1) if m else r.headers.get("sourcemap") or r.headers.get("x-sourcemap")
                if ref and not ref.startswith("data:"):
                    full = urllib.parse.urljoin(r.url, ref)
                    if full not in self._seen_assets:
                        self._seen_assets.add(full)
                        asset_queue.appendleft(("sourcemap", full))
            if kind == "sourcemap":
                self._unpack_sourcemap(url, r.body)
        if asset_queue:
            self.res.skipped.append((f"{len(asset_queue)} more assets", "asset limit reached"))
        (self.out / "crawl.json").write_text(json.dumps({
            "start_url": self.start_url,
            "pages": [{k: v for k, v in p.__dict__.items() if k not in ("html", "inline_scripts")} for p in self.res.pages],
            "assets": [a.__dict__ for a in self.res.assets],
            "skipped": self.res.skipped,
        }, indent=2, default=list))
        return self.res

    def _record_asset(self, url: str, kind: str, r: Response) -> Asset:
        a = Asset(url, kind, r.status, len(r.body), r.content_type, error=r.error)
        if r.body and (r.ok or r.truncated):
            ext = {"css": ".css", "js": ".js", "sourcemap": ".map"}.get(kind, "")
            a.saved_as = self._save(_local_path(r.url, ext), r.body)
        self.res.assets.append(a)
        if not self._is_internal(url):
            self.res.external_hosts.add(urllib.parse.urlsplit(url).hostname or "")
        return a

    def _parse_page(self, r: Response) -> Page:
        html = r.text()
        ps = _Parser()
        try:
            ps.feed(html)
        except Exception:
            pass
        base = r.url
        page = Page(r.url, r.status, ps.title.strip(), ps.meta.get("description", ""), r.headers, html)
        page.saved_as = self._save(_local_path(r.url, ".html"), r.body)
        page.meta = dict(ps.meta)
        page.meta["_html_attrs"] = ps.html_attrs
        page.forms = [dict(f, action=urllib.parse.urljoin(base, f["action"])) for f in ps.forms]
        page.inline_scripts = ps.inline_scripts
        for block in ps.jsonld:
            try:
                data = json.loads(block)
                items = data if isinstance(data, list) else data.get("@graph", [data])
                for it in items:
                    t = it.get("@type") if isinstance(it, dict) else None
                    if t:
                        page.jsonld_types += t if isinstance(t, list) else [t]
            except Exception:
                pass
        page.links = []
        for href in ps.links:
            if href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
                continue
            page.links.append(urllib.parse.urljoin(base, href.split("#")[0]))
        assets = []
        for kind, items in (("js", ps.scripts), ("css", ps.styles), ("media", ps.images), ("other", ps.others)):
            for src in items:
                if src.startswith("data:") or not src.strip():
                    continue
                full = urllib.parse.urljoin(base, src.strip())
                if kind == "other":
                    ext = posixpath.splitext(urllib.parse.urlsplit(full).path)[1].lower()
                    kind_ = "css" if ext == ".css" else "js" if ext in (".js", ".mjs") else "other"
                else:
                    kind_ = kind
                assets.append((kind_, full))
        for style in ps.inline_styles:
            for m in CSS_URL.finditer(style):
                ref = (m.group(1) or m.group(2) or "").strip()
                if ref and not ref.startswith("data:"):
                    assets.append(("media", urllib.parse.urljoin(base, ref)))
        page.meta["_assets"] = assets
        page.meta["_iframes"] = [urllib.parse.urljoin(base, s) for s in ps.iframes]
        # Save inline scripts so the code base is complete.
        for i, (_, code) in enumerate(ps.inline_scripts):
            rel = _local_path(r.url, ".html").rsplit(".html", 1)[0] + f".inline-{i + 1}.js"
            self._save(rel, code.encode())
        return page

    def _unpack_sourcemap(self, url: str, body: bytes) -> None:
        """Source maps often ship the original source files; recreate that tree."""
        try:
            sm = json.loads(body)
        except Exception:
            return
        sources = sm.get("sources") or []
        contents = sm.get("sourcesContent") or []
        host = re.sub(r"[^\w.\-]", "_", urllib.parse.urlsplit(url).netloc)
        for i, src in enumerate(sources):
            clean = re.sub(r"^(webpack|vite|rollup|ng|turbopack)?:/*", "", src)
            clean = re.sub(r"^\./|^(\.\./)+", "", clean).lstrip("/") or f"source_{i}"
            safe = "/".join(re.sub(r"[^\w.\-@+]", "_", s)[:120] for s in clean.split("/") if s not in ("", ".", ".."))
            self.res.source_files.append(safe)
            if i < len(contents) and contents[i]:
                dest = self.out / "original-sources" / host / safe
                dest.parent.mkdir(parents=True, exist_ok=True)
                if not dest.exists():
                    dest.write_text(contents[i], encoding="utf-8")
