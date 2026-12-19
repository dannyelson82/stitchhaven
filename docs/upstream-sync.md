# Upstream sync log

StitchHaven merges fixes from CrossStitchHelper (`upstream` remote,
https://github.com/matthieuEv/CrossStitchHelper) by hand, mostly
`backend/app/type_*.py`, `grid_lines.py`, `fingerprint.py` and fixtures. Record every
merge here.

| Date | Upstream commit | What was taken | Notes |
|---|---|---|---|
| 2026-12-19 | 3613014 | Whole history, fork point | Cloned with full history; StitchHaven work starts after this commit |

How to check for new upstream work:

```bash
git fetch upstream
git log --oneline HEAD..upstream/main
```
