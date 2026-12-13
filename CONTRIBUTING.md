# Contributing to SiteXray

Thanks for helping. These contributions are the most useful:

1. **New technology fingerprints** in `sitexray/signatures.py`. Each entry should come with a site that shows it.
2. **Fewer false positives.** If the report says something wrong, open an issue with the URL and the evidence line from the report.
3. **Better site-type rules** in `SITE_TYPES` in `sitexray/analyze.py`.

## Ground rules

- Keep it **standard library only**, so it keeps running on phones (Termux) without a build step.
- Never weaken the defaults: robots.txt on, 1 second delay, private addresses blocked.
- Run `python -m pytest -q` before you open a pull request. The tests run offline against `tests/fixture_site/`.
