"""Command line: `sitexray https://example.com` or `sitexray --web`."""
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="sitexray",
                                 description="Download a website's public front-end code and explain how it is built.")
    ap.add_argument("url", nargs="?", help="website to inspect, e.g. example.com")
    ap.add_argument("--web", action="store_true", help="start the one-click web page instead")
    ap.add_argument("--host", default="127.0.0.1", help="web page address (use 0.0.0.0 to open it from your phone on the same Wi-Fi)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true", help="do not open a browser tab automatically")
    ap.add_argument("-o", "--out", default="reports", help="output folder (default: reports)")
    ap.add_argument("--pages", type=int, default=25, help="max pages to crawl (default 25)")
    ap.add_argument("--assets", type=int, default=400, help="max files (JS, CSS, images...) to download (default 400)")
    ap.add_argument("--delay", type=float, default=1.0, help="seconds between requests to the same host (default 1)")
    ap.add_argument("--no-media", action="store_true", help="skip images, fonts and video; code only")
    ap.add_argument("--ignore-robots", action="store_true", help="ignore robots.txt (only for sites you own)")
    ap.add_argument("--allow-private", action="store_true", help="allow localhost / private network addresses")
    args = ap.parse_args(argv)

    if args.web or not args.url:
        if not args.url and not args.web:
            print("No URL given, starting the web page. Use --help for options.")
        from .web import serve
        serve(args.host, args.port, args.out, open_browser=not args.no_browser, allow_private=args.allow_private)
        return

    from .core import inspect_site
    r = inspect_site(args.url, args.out, max_pages=args.pages, max_assets=args.assets, delay=args.delay,
                     include_media=not args.no_media, respect_robots=not args.ignore_robots,
                     allow_private=args.allow_private)
    print()
    print("Site type :", ", ".join(r["site_type"]) or "unknown")
    print("Tech      :", ", ".join(r["techs"]) or "nothing recognised")
    print("Report    :", r["html"])
    print("Markdown  :", r["markdown"])
    print("Zip       :", r["zip"])
    sys.exit(0 if r["pages"] else 1)


if __name__ == "__main__":
    main()
