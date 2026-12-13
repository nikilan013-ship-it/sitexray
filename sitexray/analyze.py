"""Turn a crawl into findings: tech stack, site type, structure and how it works."""
from __future__ import annotations

import re
import urllib.parse
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .crawl import CrawlResult
from .signatures import SIGNATURES

MAX_SCAN = 3_000_000  # bytes of JS/CSS text to scan per file


@dataclass
class Tech:
    name: str
    category: str
    evidence: list = field(default_factory=list)
    version: str = ""
    implied_by: str = ""


@dataclass
class Analysis:
    techs: dict = field(default_factory=dict)
    site_type: list = field(default_factory=list)  # (label, score, reasons)
    api_endpoints: list = field(default_factory=list)
    third_party: dict = field(default_factory=dict)
    features: list = field(default_factory=list)
    rendering: str = ""
    stats: dict = field(default_factory=dict)
    how_it_works: list = field(default_factory=list)
    security_headers: dict = field(default_factory=dict)


def _rx(p: str):
    return re.compile(p, re.I)


VERSION_PATTERNS = {
    "jQuery": [r"jquery[.\-@/]v?(\d+\.\d+(?:\.\d+)?)", r"jQuery v(\d+\.\d+\.\d+)"],
    "Bootstrap": [r"bootstrap@(\d+\.\d+\.\d+)", r"Bootstrap v(\d+\.\d+\.\d+)", r"bootstrap/(\d+\.\d+\.\d+)"],
    "WordPress": [r"WordPress (\d+\.\d+(?:\.\d+)?)", r"ver=(\d+\.\d+(?:\.\d+)?)"],
    "Angular": [r"ng-version=\"([\d.]+)\""],
    "React": [r"react@(\d+\.\d+\.\d+)", r"React v?(\d+\.\d+\.\d+)"],
    "Vue.js": [r"vue@(\d+\.\d+\.\d+)", r"Vue\.js v(\d+\.\d+\.\d+)"],
    "Next.js": [r"\"buildId\""],
    "PHP": [r"PHP/(\d+\.\d+(?:\.\d+)?)"],
    "Nginx": [r"nginx/(\d+\.\d+(?:\.\d+)?)"],
    "Apache": [r"Apache/(\d+\.\d+(?:\.\d+)?)"],
}

SITE_TYPES = {
    "Online store / e-commerce": [r"add[\s_-]?to[\s_-]?cart|\bcheckout\b|/cart\b|/products?/|\bbuy now\b|\bshipping\b|₹\s?\d|\$\d+\.\d\d", "Product", "Offer"],
    "Blog / content site": [r"/blog/|/posts?/|<article|rss\+xml|\bcomments?\b|/tag/|/category/", "BlogPosting", "Article"],
    "News / media": [r"/news/|breaking|editor|\bjournalist|newsletter", "NewsArticle"],
    "SaaS / product landing page": [r"\bpricing\b|sign[\s-]?up|free trial|get started|book a demo|\bdashboard\b|/login", "SoftwareApplication"],
    "Documentation": [r"/docs?/|getting started|api reference|\binstallation\b|table of contents|sidebar", "TechArticle"],
    "Portfolio / personal site": [r"\bportfolio\b|about me|my work|\bresume\b|\bhire me\b", "Person"],
    "Company / business site": [r"about us|our team|contact us|our services|\bcareers\b", "Organization", "LocalBusiness"],
    "Web app (logged-in tool)": [r"\blog ?in\b|\bsign ?in\b|password|\bdashboard\b|\baccount\b"],
    "Government / public service": [r"\.gov\b|\.gov\.in|\.nic\.in|ministry|government|citizen"],
    "Education": [r"\bcourses?\b|students?|university|\bschool\b|admission|lesson", "Course", "EducationalOrganization"],
    "Open-source / developer project": [r"github\.com/[\w-]+|open[- ]source|\bdownloads?\b|npm install|pip install|\breleases?\b|\bchangelog\b|\blicen[cs]e\b"],
    "Forum / community": [r"\bforums?\b|\breplies\b|\bupvotes?\b|new topic|\bposted by\b", "DiscussionForumPosting"],
}

ENDPOINT_RX = re.compile(r"""["'`]((?:https?://[^"'`\s]+)?/(?:api|v\d|graphql|rest|wp-json|ajax|rpc|_next/data|trpc)(?:/[^"'`\s<>{}]*)?)["'`]""")
FETCH_RX = re.compile(r"""(?:fetch|axios\.(?:get|post|put|delete|patch)|\$\.(?:ajax|get|post|getJSON)|\.open)\(\s*["'`]([^"'`]+)["'`]""")


def _read(path: Path) -> str:
    try:
        return path.read_bytes()[:MAX_SCAN].decode("utf-8", "replace")
    except OSError:
        return ""


def _visible(html: str) -> str:
    """Lower-cased text a visitor can read, plus link targets (scripts and styles removed)."""
    h = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html)
    hrefs = " ".join(re.findall(r'href="([^"]+)"', h))
    return (re.sub(r"<[^>]+>", " ", h) + " " + hrefs).lower()


def analyze(res: CrawlResult) -> Analysis:
    out = Path(res.out_dir)
    a = Analysis()
    html_all = "\n".join(p.html for p in res.pages)
    head_page = res.pages[0] if res.pages else None
    headers_all = defaultdict(set)
    for p in res.pages:
        for k, v in p.headers.items():
            headers_all[k].add(v)
    asset_urls = [x.url for x in res.assets]
    js_texts, css_texts = [], []
    for x in res.assets:
        if not x.saved_as:
            continue
        if x.kind == "js" or x.content_type.endswith("javascript"):
            js_texts.append((x.url, _read(out / x.saved_as)))
        elif x.kind == "css" or x.content_type == "text/css":
            css_texts.append((x.url, _read(out / x.saved_as)))
    for p in res.pages:
        for i, (_, code) in enumerate(p.inline_scripts):
            js_texts.append((f"{p.url} (inline script {i + 1})", code[:MAX_SCAN]))
    meta_all = defaultdict(set)
    for p in res.pages:
        for k, v in p.meta.items():
            if not k.startswith("_") and isinstance(v, str):
                meta_all[k].add(v)
    cookies = sorted(set(res.cookies))

    def hit(sig, why):
        t = a.techs.setdefault(sig["name"], Tech(sig["name"], sig["category"]))
        key = why.split(":")[0] if why.startswith("header ") else why
        if len(t.evidence) < 4 and all(not e.startswith(key) for e in t.evidence):
            t.evidence.append(why)

    for sig in SIGNATURES:
        for h, pat in (sig.get("headers") or {}).items():
            for v in headers_all.get(h, ()):
                if _rx(pat).search(v):
                    hit(sig, f"header {h}: {v[:60]}")
                    break
        if sig.get("cookies"):
            for c in cookies:
                if _rx(sig["cookies"]).search(c):
                    hit(sig, f"cookie {c}")
        for m, pat in (sig.get("meta") or {}).items():
            for v in meta_all.get(m, ()):
                if _rx(pat).search(v):
                    hit(sig, f"meta {m}=\"{v[:60]}\"")
        if sig.get("html"):
            m = _rx(sig["html"]).search(html_all)
            if m:
                hit(sig, f"HTML contains \"{m.group(0)[:60]}\"")
        if sig.get("script"):
            rx = _rx(sig["script"])
            for u in asset_urls:
                if rx.search(u):
                    hit(sig, f"loads {u[:100]}")
                    break
        if sig.get("js"):
            rx = _rx(sig["js"])
            for u, t in js_texts:
                m = rx.search(t)
                if m:
                    hit(sig, f"JS {u.rsplit('/', 1)[-1][:60]} contains \"{m.group(0)[:50]}\"")
                    break
        if sig.get("css"):
            rx = _rx(sig["css"])
            for u, t in css_texts:
                m = rx.search(t)
                if m:
                    hit(sig, f"CSS {u.rsplit('/', 1)[-1][:60]} contains \"{m.group(0)[:40]}\"")
                    break
        if sig.get("sourcemap") and res.source_files:
            n = sum(1 for s in res.source_files if _rx(sig["sourcemap"]).search(s))
            if n:
                hit(sig, f"{n} original .ts/.tsx files listed in source maps")

    # implied technologies
    by_name = {s["name"]: s for s in SIGNATURES}
    for t in list(a.techs.values()):
        for imp in by_name.get(t.name, {}).get("implies", []):
            if imp not in a.techs:
                cat = by_name.get(imp, {}).get("category", "Back-end (inferred)")
                a.techs[imp] = Tech(imp, cat, [f"implied by {t.name}"], implied_by=t.name)

    # versions
    blob = html_all + "\n" + "\n".join(asset_urls) + "\n" + "\n".join(
        f"{k}: {' '.join(v)}" for k, v in headers_all.items()) + "\n".join(" ".join(v) for v in meta_all.values())
    js_heads = "\n".join(t[:3000] for _, t in js_texts) + "\n".join(t[:2000] for _, t in css_texts)
    for name, pats in VERSION_PATTERNS.items():
        if name in a.techs:
            for pat in pats:
                m = re.search(pat, blob + js_heads, re.I)
                if m and m.groups():
                    a.techs[name].version = m.group(1)
                    break

    # API endpoints & calls seen in JS
    eps = Counter()
    static = (".js", ".mjs", ".css", ".png", ".jpg", ".svg", ".webp", ".woff", ".woff2", ".ico", ".map")
    for _, t in js_texts:
        for m in ENDPOINT_RX.finditer(t):
            if not m.group(1).split("?")[0].endswith(static):
                eps[m.group(1)[:150].rstrip("\\")] += 1
        for m in FETCH_RX.finditer(t):
            u = m.group(1)
            if u.startswith(("/", "http")) and not u.split("?")[0].endswith(static):
                eps[u[:150]] += 1
    a.api_endpoints = [e for e, _ in eps.most_common(60)]

    # third parties
    tp = defaultdict(int)
    base = urllib.parse.urlsplit(res.start_url).hostname or ""
    root = ".".join(base.split(".")[-2:])
    for u in asset_urls + [l for l in res.external_links]:
        h = urllib.parse.urlsplit(u).hostname or ""
        if h and not h.endswith(root):
            tp[h] += 1
    a.third_party = dict(sorted(tp.items(), key=lambda kv: -kv[1])[:40])

    # rendering style
    text_len = len(re.sub(r"<[^>]+>|\s+", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", head_page.html))) if head_page else 0
    spa_root = bool(re.search(r"<div id=\"(root|app|__next|__nuxt|svelte)\"[^>]*>\s*</div>", html_all))
    names = set(a.techs)
    if spa_root and text_len < 1500:
        a.rendering = "Client-side rendered single-page app: the server sends a near-empty HTML shell and JavaScript builds the page in the browser."
    elif names & {"Next.js", "Nuxt", "Remix", "SvelteKit", "Astro", "Gatsby"}:
        a.rendering = "Server-side rendered or pre-rendered pages with JavaScript hydration: HTML arrives ready to read, then a JS framework takes over for interactivity."
    elif names & {"Hugo", "Jekyll", "MkDocs", "Sphinx", "Docusaurus", "VitePress", "GitHub Pages"}:
        a.rendering = "Static site: pages are built ahead of time and served as plain files."
    elif names & {"WordPress", "Drupal", "Joomla", "Shopify", "Magento / Adobe Commerce", "Ghost", "PHP", "Django", "Ruby on Rails", "ASP.NET", "Laravel"}:
        a.rendering = "Traditional server-rendered site: the server builds each HTML page on request (often from a database), with JavaScript for extras."
    else:
        a.rendering = "Mostly server-delivered HTML (static or server-rendered); no strong single-page-app signals."

    # site type
    visible = [_visible(p.html) + " " + p.url.lower() for p in res.pages]
    types = Counter(t for p in res.pages for t in p.jsonld_types)
    for label, rules in SITE_TYPES.items():
        score, reasons = 0, []
        pat, schema = rules[0], rules[1:]
        words = Counter(m.group(0).strip() for v in visible for m in re.finditer(pat, v))
        pages_hit = sum(1 for v in visible if re.search(pat, v))
        if words:
            score += 6 * len(words) + round(10 * pages_hit / max(1, len(visible)))
            reasons.append("mentions " + ", ".join(f'"{w}"' for w, _ in words.most_common(4)))
        for s in schema:
            if types.get(s):
                score += 15
                reasons.append(f"structured data @type {s}")
        if label.startswith("Online store") and names & {"Shopify", "WooCommerce", "Magento / Adobe Commerce", "BigCommerce", "PrestaShop"}:
            score += 40
            reasons.append("e-commerce platform detected")
        if label.startswith("Blog") and names & {"WordPress", "Ghost", "Hugo", "Jekyll"}:
            score += 10
            reasons.append("blogging platform detected")
        if label.startswith("Documentation") and names & {"Docusaurus", "MkDocs", "Sphinx", "VitePress"}:
            score += 40
            reasons.append("docs generator detected")
        if score:
            a.site_type.append((label, score, reasons))
    a.site_type.sort(key=lambda x: -x[1])
    a.site_type = a.site_type[:3]

    # features
    forms = [f for p in res.pages for f in p.forms]
    ftypes = Counter()
    for f in forms:
        kinds = {x["type"] for x in f["fields"]}
        names_ = " ".join(x["name"].lower() for x in f["fields"])
        if "password" in kinds:
            ftypes["login / sign-up form"] += 1
        elif "search" in kinds or re.search(r"\b(q|s|search|query)\b", names_):
            ftypes["search box"] += 1
        elif "email" in kinds or "email" in names_:
            ftypes["email / contact / newsletter form"] += 1
        elif f["fields"]:
            ftypes["other form"] += 1
    a.features = [f"{k} ({v})" for k, v in ftypes.items()]
    iframes = {urllib.parse.urlsplit(u).hostname for p in res.pages for u in p.meta.get("_iframes", [])}
    if iframes:
        a.features.append("embeds iframes from: " + ", ".join(sorted(h for h in iframes if h)[:8]))
    langs = {p.meta.get("_html_attrs", {}).get("lang", "") for p in res.pages} - {""}
    if langs:
        a.features.append("page language: " + ", ".join(sorted(langs)))
    if res.sitemap_urls:
        a.features.append("publishes sitemap(s): " + ", ".join(res.sitemap_urls[:3]))
    if types:
        a.features.append("structured data (schema.org): " + ", ".join(f"{t}" for t, _ in types.most_common(8)))
    if any("og:title" in p.meta for p in res.pages):
        a.features.append("Open Graph tags for social sharing")

    # security headers
    if head_page:
        for h in ("strict-transport-security", "content-security-policy", "x-frame-options",
                  "x-content-type-options", "referrer-policy", "permissions-policy"):
            a.security_headers[h] = head_page.headers.get(h, "")

    # stats
    kinds = Counter(x.kind for x in res.assets if x.saved_as)
    a.stats = {
        "pages": len(res.pages),
        "assets_saved": sum(1 for x in res.assets if x.saved_as),
        "bytes_saved": sum(x.size for x in res.assets if x.saved_as) + sum(len(p.html) for p in res.pages),
        "by_kind": dict(kinds),
        "inline_scripts": sum(len(p.inline_scripts) for p in res.pages),
        "original_source_files": len(res.source_files),
        "skipped": len(res.skipped),
    }

    a.how_it_works = _story(res, a)
    return a


def _story(res: CrawlResult, a: Analysis) -> list[str]:
    cats = defaultdict(list)
    for t in a.techs.values():
        cats[t.category].append(t.name)
    s = []
    if a.site_type:
        s.append(f"Most likely site type: **{a.site_type[0][0]}**.")
    hosting = cats.get("Hosting", []) + cats.get("CDN", []) + cats.get("CDN / Security", [])
    if hosting:
        s.append(f"Requests are served through {', '.join(hosting)}.")
    srv = cats.get("Web server", [])
    if srv:
        s.append(f"The web server identifies itself as {', '.join(srv)}.")
    s.append(a.rendering)
    fe = cats.get("Web framework", []) + cats.get("JavaScript framework", []) + cats.get("Static site generator", [])
    if fe:
        s.append(f"The front end is built with {', '.join(fe)}.")
    cms = cats.get("CMS", []) + cats.get("E-commerce", []) + cats.get("Website builder", []) + cats.get("Headless CMS", [])
    if cms:
        s.append(f"Content is managed with {', '.join(cms)}.")
    be = cats.get("Back-end framework", []) + cats.get("Back-end language", []) + cats.get("Back-end service", [])
    if be:
        s.append(f"Public signals suggest the back end uses {', '.join(be)} (inferred, not confirmed).")
    if a.api_endpoints:
        s.append(f"The JavaScript talks to {len(a.api_endpoints)} API-like URLs, for example `{a.api_endpoints[0]}`.")
    extra = [c for c in ("Analytics", "Tag manager", "Advertising", "Payments", "Authentication", "Live chat", "Error tracking") if c in cats]
    if extra:
        s.append("Third-party services: " + "; ".join(f"{c.lower()}: {', '.join(cats[c])}" for c in extra) + ".")
    if res.source_files:
        s.append(f"Public source maps exposed {len(res.source_files)} original source file names, which shows how the code base is organised.")
    return s
