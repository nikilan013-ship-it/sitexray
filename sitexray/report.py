"""Write report.md, report.html and a zip of everything collected."""
from __future__ import annotations

import datetime as dt
import html
import re
import urllib.parse
import zipfile
from collections import defaultdict
from pathlib import Path

from . import __version__
from .analyze import Analysis
from .crawl import CrawlResult

LOGO = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" role="img" aria-label="SiteXray logo"> <defs> <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"> <stop offset="0" stop-color="#0B1F3A"/> <stop offset="1" stop-color="#06111F"/> </linearGradient> <linearGradient id="beam" x1="0" y1="0" x2="0" y2="1"> <stop offset="0" stop-color="#22E3C4" stop-opacity="0"/> <stop offset="0.5" stop-color="#22E3C4" stop-opacity="0.55"/> <stop offset="1" stop-color="#22E3C4" stop-opacity="0"/> </linearGradient> <clipPath id="screen"><rect x="44" y="78" width="168" height="118" rx="6"/></clipPath> </defs> <rect rx="56" fill="url(#bg)"/> <rect x="36" y="52" width="184" height="152" rx="14" fill="none" stroke="#8FB3D9" stroke-width="8"/> <line x1="36" y1="78" x2="220" y2="78" stroke="#8FB3D9" stroke-width="8"/> <circle cx="56" cy="65" r="5" fill="#FF6B6B"/> <circle cx="72" cy="65" r="5" fill="#FFC857"/> <circle cx="88" cy="65" r="5" fill="#22E3C4"/> <g clip-path="url(#screen)"> <rect x="44" y="104" width="168" height="64" fill="url(#beam)"/> <path d="M100 112 L78 137 L100 162" fill="none" stroke="#22E3C4" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/> <path d="M156 112 L178 137 L156 162" fill="none" stroke="#22E3C4" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/> <path d="M138 106 L118 168" fill="none" stroke="#E8F6FF" stroke-width="10" stroke-linecap="round"/> </g> <line x1="28" y1="137" x2="228" y2="137" stroke="#22E3C4" stroke-width="3" stroke-dasharray="2 8" stroke-linecap="round" opacity="0.9"/> </svg>'
FAVICON = 'data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A//www.w3.org/2000/svg%22%20viewBox%3D%220%200%20256%20256%22%20width%3D%22256%22%20height%3D%22256%22%20role%3D%22img%22%20aria-label%3D%22SiteXray%20logo%22%3E%20%3Cdefs%3E%20%3ClinearGradient%20id%3D%22bg%22%20x1%3D%220%22%20y1%3D%220%22%20x2%3D%221%22%20y2%3D%221%22%3E%20%3Cstop%20offset%3D%220%22%20stop-color%3D%22%230B1F3A%22/%3E%20%3Cstop%20offset%3D%221%22%20stop-color%3D%22%2306111F%22/%3E%20%3C/linearGradient%3E%20%3ClinearGradient%20id%3D%22beam%22%20x1%3D%220%22%20y1%3D%220%22%20x2%3D%220%22%20y2%3D%221%22%3E%20%3Cstop%20offset%3D%220%22%20stop-color%3D%22%2322E3C4%22%20stop-opacity%3D%220%22/%3E%20%3Cstop%20offset%3D%220.5%22%20stop-color%3D%22%2322E3C4%22%20stop-opacity%3D%220.55%22/%3E%20%3Cstop%20offset%3D%221%22%20stop-color%3D%22%2322E3C4%22%20stop-opacity%3D%220%22/%3E%20%3C/linearGradient%3E%20%3CclipPath%20id%3D%22screen%22%3E%3Crect%20x%3D%2244%22%20y%3D%2278%22%20width%3D%22168%22%20height%3D%22118%22%20rx%3D%226%22/%3E%3C/clipPath%3E%20%3C/defs%3E%20%3Crect%20width%3D%22256%22%20height%3D%22256%22%20rx%3D%2256%22%20fill%3D%22url%28%23bg%29%22/%3E%20%3Crect%20x%3D%2236%22%20y%3D%2252%22%20width%3D%22184%22%20height%3D%22152%22%20rx%3D%2214%22%20fill%3D%22none%22%20stroke%3D%22%238FB3D9%22%20stroke-width%3D%228%22/%3E%20%3Cline%20x1%3D%2236%22%20y1%3D%2278%22%20x2%3D%22220%22%20y2%3D%2278%22%20stroke%3D%22%238FB3D9%22%20stroke-width%3D%228%22/%3E%20%3Ccircle%20cx%3D%2256%22%20cy%3D%2265%22%20r%3D%225%22%20fill%3D%22%23FF6B6B%22/%3E%20%3Ccircle%20cx%3D%2272%22%20cy%3D%2265%22%20r%3D%225%22%20fill%3D%22%23FFC857%22/%3E%20%3Ccircle%20cx%3D%2288%22%20cy%3D%2265%22%20r%3D%225%22%20fill%3D%22%2322E3C4%22/%3E%20%3Cg%20clip-path%3D%22url%28%23screen%29%22%3E%20%3Crect%20x%3D%2244%22%20y%3D%22104%22%20width%3D%22168%22%20height%3D%2264%22%20fill%3D%22url%28%23beam%29%22/%3E%20%3Cpath%20d%3D%22M100%20112%20L78%20137%20L100%20162%22%20fill%3D%22none%22%20stroke%3D%22%2322E3C4%22%20stroke-width%3D%2210%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22/%3E%20%3Cpath%20d%3D%22M156%20112%20L178%20137%20L156%20162%22%20fill%3D%22none%22%20stroke%3D%22%2322E3C4%22%20stroke-width%3D%2210%22%20stroke-linecap%3D%22round%22%20stroke-linejoin%3D%22round%22/%3E%20%3Cpath%20d%3D%22M138%20106%20L118%20168%22%20fill%3D%22none%22%20stroke%3D%22%23E8F6FF%22%20stroke-width%3D%2210%22%20stroke-linecap%3D%22round%22/%3E%20%3C/g%3E%20%3Cline%20x1%3D%2228%22%20y1%3D%22137%22%20x2%3D%22228%22%20y2%3D%22137%22%20stroke%3D%22%2322E3C4%22%20stroke-width%3D%223%22%20stroke-dasharray%3D%222%208%22%20stroke-linecap%3D%22round%22%20opacity%3D%220.9%22/%3E%20%3C/svg%3E'

CATEGORY_ORDER = ["Hosting", "CDN", "CDN / Security", "Cache", "Web server", "Back-end language", "Back-end framework",
                  "Back-end service", "API style", "CMS", "Headless CMS", "E-commerce", "Website builder", "Web framework",
                  "JavaScript framework", "Static site generator", "Documentation", "JavaScript library", "UI library",
                  "CSS framework", "CSS-in-JS", "Build tool", "Language", "Fonts", "Icon set", "Analytics", "Tag manager",
                  "Advertising", "Error tracking", "Live chat", "Marketing", "Payments", "Authentication", "Security",
                  "Cookie consent", "Maps", "Video", "Progressive Web App", "Protocol", "Security header"]


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _tree(root: Path, max_lines: int = 300) -> list[str]:
    if not root.exists():
        return []
    lines: list[str] = []

    def walk(d: Path, prefix: str):
        entries = sorted(d.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        for i, e in enumerate(entries):
            if len(lines) >= max_lines:
                return
            last = i == len(entries) - 1
            branch = "└── " if last else "├── "
            if e.is_dir():
                lines.append(f"{prefix}{branch}{e.name}/")
                walk(e, prefix + ("    " if last else "│   "))
            else:
                lines.append(f"{prefix}{branch}{e.name}  ({_size(e.stat().st_size)})")

    walk(root, "")
    if len(lines) >= max_lines:
        lines.append(f"… (tree cut at {max_lines} lines, see the files folder for everything)")
    return lines


def _page_tree(res: CrawlResult) -> list[str]:
    paths = sorted({urllib.parse.urlsplit(p.url).path or "/" for p in res.pages})
    return [f"{'  ' * max(0, path.rstrip('/').count('/') - 1)}- `{path}`" for path in paths]


def build_markdown(res: CrawlResult, a: Analysis) -> str:
    host = urllib.parse.urlsplit(res.start_url).hostname
    first = res.pages[0] if res.pages else None
    md = [f"# Site report: {host}", "",
          f"Scanned `{res.start_url}` on {dt.datetime.now().strftime('%d %b %Y %H:%M')} with SiteXray {__version__}.", ""]
    if first:
        md += [f"**Title:** {first.title or '(none)'}  ", f"**Description:** {first.description or '(none)'}", ""]
    md += ["## Summary", ""] + [f"- {s}" for s in a.how_it_works] + [""]
    md += ["## What kind of site", ""]
    if a.site_type:
        for label, score, reasons in a.site_type:
            md.append(f"- **{label}** (score {score}): {', '.join(reasons)}")
    else:
        md.append("- Not enough signals to classify.")
    md += ["", "## Tech stack", "", "| Category | Technology | Version | Evidence |", "|---|---|---|---|"]
    order = {c: i for i, c in enumerate(CATEGORY_ORDER)}
    for t in sorted(a.techs.values(), key=lambda t: (order.get(t.category, 99), t.name)):
        ev = "; ".join(t.evidence).replace("|", "\\|")
        md.append(f"| {t.category} | {t.name} | {t.version or ''} | {ev} |")
    if not a.techs:
        md.append("| | Nothing recognised | | |")
    md += ["", "> Server-side code is never public. Back-end entries above are educated guesses from headers, "
           "cookies and URLs, and can be wrong or hidden on purpose.", ""]
    md += ["## How it works", "", f"- **Rendering:** {a.rendering}"]
    for f in a.features:
        md.append(f"- {f}")
    if a.api_endpoints:
        md += ["", "**API-like URLs found in the JavaScript** (what the page talks to):", ""]
        md += [f"- `{e}`" for e in a.api_endpoints[:40]]
    if a.third_party:
        md += ["", "**Third-party hosts used:**", ""]
        md += [f"- {h} ({n})" for h, n in a.third_party.items()]
    if a.security_headers:
        md += ["", "**Security headers on the home page:**", ""]
        for h, v in a.security_headers.items():
            md.append(f"- {h}: {'`' + v[:100] + '`' if v else 'missing'}")
    md += ["", "## Pages crawled", ""]
    for p in res.pages:
        md.append(f"- [{p.title.strip()[:80] or p.url}]({p.url}) ({p.status}), saved as `{p.saved_as}`")
    md += ["", "### Site map (from crawled links)", ""] + _page_tree(res)
    out = Path(res.out_dir)
    md += ["", "## Downloaded code base", "",
           f"{a.stats['pages']} pages, {a.stats['assets_saved']} files, {_size(a.stats['bytes_saved'])} total. "
           f"By type: {', '.join(f'{k} {v}' for k, v in a.stats['by_kind'].items()) or 'none'}. "
           f"Inline scripts saved separately: {a.stats['inline_scripts']}.", "", "```"] + _tree(out / "files") + ["```"]
    if res.source_files:
        md += ["", "## Original source structure (from public source maps)", "",
               "These files were listed by the site's own source maps. Where the map included the code, it is in `original-sources/`.", "", "```"]
        md += _tree(out / "original-sources", 400) or sorted(set(res.source_files))[:400]
        md += ["```"]
    if res.skipped:
        md += ["", "## Skipped", ""] + [f"- {u}: {why}" for u, why in res.skipped[:100]]
    md += ["", "---", "Only publicly served files were collected, following robots.txt at a slow, polite rate. "
           "Respect the site's copyright and terms when you reuse anything."]
    return "\n".join(md) + "\n"


def md_to_html(md: str, title: str) -> str:
    """Small Markdown subset converter, enough for our own report."""
    out, in_code, in_list, in_table = [], False, False, False

    def inline(s: str) -> str:
        s = html.escape(s)
        s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2" rel="noopener noreferrer">\1</a>', s)
        return s

    for line in md.splitlines():
        if line.startswith("```"):
            out.append("</pre>" if in_code else "<pre>")
            in_code = not in_code
            continue
        if in_code:
            out.append(html.escape(line))
            continue
        if in_list and not line.lstrip().startswith("- "):
            out.append("</ul>")
            in_list = False
        if in_table and not line.startswith("|"):
            out.append("</table></div>")
            in_table = False
        if line.startswith("#"):
            lvl = len(line) - len(line.lstrip("#"))
            out.append(f"<h{lvl}>{inline(line[lvl:].strip())}</h{lvl}>")
        elif line.lstrip().startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline(line.lstrip()[2:])}</li>")
        elif line.startswith("|"):
            cells = [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip("|"))]
            if set("".join(cells)) <= {"-"}:
                continue
            tag = "th" if not in_table else "td"
            if not in_table:
                out.append('<div class="tw"><table>')
                in_table = True
            out.append("<tr>" + "".join(f"<{tag}>{inline(c)}</{tag}>" for c in cells) + "</tr>")
        elif line.startswith("> "):
            out.append(f"<blockquote>{inline(line[2:])}</blockquote>")
        elif line.strip() == "---":
            out.append("<hr>")
        elif line.strip():
            out.append(f"<p>{inline(line)}</p>")
    if in_list:
        out.append("</ul>")
    if in_table:
        out.append("</table></div>")
    css = """body{font:15px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;max-width:960px;margin:0 auto;padding:16px;color:#1d1d1f;background:#fafafa}
h1{font-size:1.6em}.brand{display:flex;align-items:center;gap:10px;font-weight:700;color:#0E9F88;text-decoration:none}.brand svg{width:32px;height:32px}h2{margin-top:1.8em;border-bottom:1px solid #ddd;padding-bottom:4px}code{background:#eee;padding:1px 4px;border-radius:4px;font-size:.9em;word-break:break-all}
pre{background:#111;color:#e6e6e6;padding:12px;border-radius:8px;overflow:auto;font-size:12px;line-height:1.35}
.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.92em}th,td{border:1px solid #ddd;padding:6px 8px;text-align:left;vertical-align:top}th{background:#f0f0f0}
blockquote{border-left:4px solid #f0a500;margin:1em 0;padding:4px 12px;background:#fff8e6}a{color:#0b63ce}
@media (prefers-color-scheme:dark){body{background:#121212;color:#e8e8e8}code{background:#2a2a2a}th{background:#222}th,td{border-color:#333}blockquote{background:#2a2410}a{color:#6cb2ff}}"""
    return (f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{html.escape(title)}</title><link rel=\"icon\" href=\"{FAVICON}\"><style>{css}</style></head><body>"
            f"<div class=\"brand\">{LOGO}<span>SiteXray</span></div>{''.join(out)}</body></html>")


def write_all(res: CrawlResult, a: Analysis) -> dict[str, str]:
    out = Path(res.out_dir)
    md = build_markdown(res, a)
    (out / "report.md").write_text(md, encoding="utf-8")
    host = urllib.parse.urlsplit(res.start_url).hostname or "site"
    (out / "report.html").write_text(md_to_html(md, f"Site report: {host}"), encoding="utf-8")
    zip_path = out.parent / f"{out.name}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in out.rglob("*"):
            if f.is_file():
                z.write(f, Path(out.name) / f.relative_to(out))
    return {"markdown": str(out / "report.md"), "html": str(out / "report.html"), "zip": str(zip_path)}
