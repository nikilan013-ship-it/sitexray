<p align="center"><img src="assets/banner.svg" alt="SiteXray: see how any website is built, in one click" width="100%"></p>

<p align="center">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-22E3C4"></a>
  <a href="https://github.com/nikilan013-ship-it/sitexray/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/nikilan013-ship-it/sitexray/actions/workflows/tests.yml/badge.svg"></a>
  <a href="https://github.com/nikilan013-ship-it/sitexray/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/nikilan013-ship-it/sitexray?color=22E3C4"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-0B1F3A">
  <img alt="Zero dependencies" src="https://img.shields.io/badge/dependencies-0-22E3C4">
  <img alt="Works on phone and laptop" src="https://img.shields.io/badge/runs%20on-Windows%20%7C%20macOS%20%7C%20Linux%20%7C%20Android-8FB3D9">
</p>

# SiteXray

### [Download for Windows](https://github.com/nikilan013-ship-it/sitexray/releases/latest) · one file, about 7 MB, no Python needed

![Type a site and press Analyze](assets/start.png)

**Paste a website, press Analyze, and see how it's built.** You get:

- **The site's public code**: every HTML page, CSS file, JavaScript bundle, inline script, image, font and icon it serves, saved in a folder tree that mirrors the site.
- **Original source structure** when the site publishes source maps (many React, Vue, Angular and Next.js sites do). The tool rebuilds the original `src/` tree, often with the real `.tsx`/`.vue` files.
- **A plain-English report** covering what kind of site it is, which tech stack it uses (framework, CMS, CSS, hosting, CDN, web server, analytics, payments, auth), how pages are rendered, which APIs the JavaScript calls, forms, third-party services, security headers and a page map.
- **One zip** with the code and the report, ready to share or open later.

It's free and open source (MIT), and it uses only the Python standard library, with no other packages to install. It runs on Windows, macOS, Linux and Android (Termux).

![Part of a real report, for my own portfolio site](assets/report.png)

## What it can and cannot see

A website's server-side code (PHP, Python, Node, database) never leaves the server, so no tool can download it. SiteXray looks at public signals such as response headers, cookies, URL patterns and generator tags, and makes an educated guess about the back end. The report labels these guesses as inferred. Everything else in the report comes from files the site sends to every visitor.

## Quick start

**Windows:** download `SiteXray.exe` from the [latest release](https://github.com/nikilan013-ship-it/sitexray/releases/latest) and double-click it. Your browser opens, ready to analyze. Windows may say the publisher is unknown, because the file is not code-signed. The release page lists its SHA-256 so you can check your download. To update, download the newest file.

**Any system with Python 3.10 or newer:**

```bash
python -m sitexray --web      # one-click page in your browser
python -m sitexray example.com # or straight from the terminal
```

## Install

You need Python 3.10 or newer.

```bash
git clone https://github.com/nikilan013-ship-it/sitexray.git
cd sitexray
pip install .          # optional: adds the `sitexray` command
```

Without installing, you can run `python -m sitexray` from the folder.

## Use it in one click (laptop)

```bash
sitexray --web
```

Your browser opens at `http://127.0.0.1:8765`. Type a site, press **Analyze**, then open the report or download the zip. Reports are saved in `./reports/`.

## Use it on your phone

**Android:** install [Termux](https://f-droid.org/packages/com.termux/), then run:

```bash
pkg install python git
git clone https://github.com/nikilan013-ship-it/sitexray.git && cd sitexray
python -m sitexray --web --no-browser
```

Open `http://127.0.0.1:8765` in your phone's browser.

**iPhone, or any phone on the same Wi-Fi as your laptop:** start the web page on the laptop with `sitexray --web --host 0.0.0.0`, then open `http://<laptop-ip>:8765` on the phone. Only do this on a network you trust, because there's no password on the page.

## Command line

```bash
sitexray example.com                 # 25 pages, 400 files, 1 s between requests
sitexray example.com --pages 100     # crawl deeper
sitexray example.com --no-media      # code only, skip images/fonts/video
sitexray example.com -o ~/Desktop/reports
```

| Option | Default | Meaning |
|---|---|---|
| `--pages N` | 25 | maximum HTML pages to crawl on the same site |
| `--assets N` | 400 | maximum other files (JS, CSS, images, maps) |
| `--delay S` | 1.0 | seconds between requests to one host (raised automatically if robots.txt asks for a `Crawl-delay`) |
| `--no-media` | off | skip images, fonts and video |
| `--ignore-robots` | off | ignore robots.txt. Only use this on sites you own |
| `--allow-private` | off | allow `localhost` and private network addresses, for testing your own local site |
| `--web`, `--host`, `--port`, `--no-browser` | | web page settings |

## Output

```
reports/example.com-20261212-101500/
├── report.html          # open this
├── report.md            # same report as Markdown (good for GitHub issues/notes)
├── crawl.json           # raw data: every page, file, status, size
├── files/               # the site's code, mirrored by host and path
│   └── example.com/
│       ├── index.html
│       ├── index.inline-1.js
│       └── assets/app.3f2a.js ...
└── original-sources/    # rebuilt from source maps, when the site publishes them
reports/example.com-20261212-101500.zip
```

## How it works

1. **Polite crawl** (`fetch.py`, `crawl.py`). It reads `robots.txt` first and skips anything it disallows, then visits same-site pages breadth-first at one request per second per host. Files over 5 MB are cut off. It refuses localhost and private IP addresses unless you pass `--allow-private`.
2. **Collect assets.** It saves scripts, stylesheets, images, `srcset` variants, icons and manifests, then the fonts and images referenced inside CSS (`url()`, `@import`), and finally the source maps that JS and CSS files point to.
3. **Fingerprint** (`signatures.py`, `analyze.py`). About 150 technology fingerprints are matched against headers, cookies, meta tags, HTML, file URLs and JS/CSS contents. Each match in the report shows the evidence it was based on.
4. **Explain.** The tool guesses the site type from visible text and schema.org data, works out the rendering style (SPA, SSR with hydration, static or server-rendered), finds API URLs in the JavaScript, and lists forms, third parties and security headers.
5. **Report** (`report.py`). It writes Markdown and HTML reports and zips everything.

## Add a technology

In your own copy, open `sitexray/signatures.py` and add an entry:

```python
{"name": "MyFramework", "category": "JavaScript framework",
 "html": r"data-myfw", "script": r"myfw(\.min)?\.js", "headers": {"x-powered-by": r"myfw"}},
```

## Tests

```bash
pip install pytest
python -m pytest -q
```

The tests start a small local fixture site, so they don't need the internet.

## Be a good citizen

- The tool only downloads what any browser would download, and it follows robots.txt by default.
- Downloaded code and images still belong to the site owner. Use them to learn and analyze, and don't republish them.
- Keep the default delay. Crawling fast can overload small sites and get your IP blocked.
- Sites that block bots in robots.txt (GitHub does, for example) are skipped, and the report says so.

## Questions and problems

[Open an issue](https://github.com/nikilan013-ship-it/sitexray/issues). Include the website and what the report got wrong. This project does not take pull requests.

## License

MIT. The logo in `assets/` is under the same license.
