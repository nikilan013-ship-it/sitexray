"""One call that does everything: crawl, analyze, report."""
from __future__ import annotations

import datetime as dt
import re
import urllib.parse
from pathlib import Path
from typing import Callable

from .analyze import analyze
from .crawl import Crawler
from .fetch import Fetcher
from .report import write_all


def inspect_site(url: str, out_root: str | Path = "reports", max_pages: int = 25, max_assets: int = 400,
                 delay: float = 1.0, include_media: bool = True, respect_robots: bool = True,
                 allow_private: bool = False, log: Callable[[str], None] = print) -> dict:
    if "://" not in url:
        url = "https://" + url.strip()
    host = urllib.parse.urlsplit(url).hostname or "site"
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_host = re.sub(r"[^\w.-]", "_", host)
    out = Path(out_root) / f"{safe_host}-{stamp}"
    fetcher = Fetcher(delay=delay, respect_robots=respect_robots, allow_private=allow_private)
    res = Crawler(url, out, fetcher, max_pages=max_pages, max_assets=max_assets,
                  include_media=include_media, log=log).run()
    if not res.pages:
        reason = res.skipped[0][1] if res.skipped else "no pages could be fetched"
        log(f"Could not fetch the start page: {reason}")
    log("Analyzing tech stack and structure")
    a = analyze(res)
    paths = write_all(res, a)
    log(f"Done: {len(res.pages)} pages, {a.stats['assets_saved']} files, {fetcher.requests_made} requests")
    return {"out_dir": str(out), **paths, "techs": sorted(a.techs), "site_type": [t[0] for t in a.site_type],
            "pages": len(res.pages), "files": a.stats["assets_saved"]}
