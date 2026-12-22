# Upstream sync log

StitchHaven merges fixes from CrossStitchHelper (`upstream` remote,
https://github.com/matthieuEv/CrossStitchHelper) by hand, mostly
`backend/app/type_*.py`, `grid_lines.py`, `fingerprint.py` and fixtures. Record every
merge here.

| Date | Upstream commit | What was taken | Notes |
|---|---|---|---|
| 2026-12-19 | 3613014 | Whole history, fork point | Cloned with full history; StitchHaven work starts after this commit |
| 2026-12-22 | 3613014 (no change) | Nothing | Phase 0.11 sync pass: `git log 3613014..upstream/main` is empty, so there was nothing to merge |

How to check for new upstream work:

```bash
git fetch upstream
git log --oneline HEAD..upstream/main
```
