# Decisions log

One line per decision made without the owner: date · decision · why · how to undo.
Full reasoning in the linked ADR.

| Date | Decision | Why | How to undo |
|---|---|---|---|
| 2026-12-19 | Created `dannyelson82/stitchhaven` (public, empty) with `gh repo create` because the README's "Import repository" step hadn't been done; history comes from cloning upstream | The plan needs the repo; public like the other Haven repos (README step 1) | Delete the repo on GitHub (Settings → Danger Zone) |
| 2026-12-19 | Work stays in local stacked branches until pushing works (OWNER-TODO #1) | GitHub refuses the first push: this machine's login lacks the `workflow` permission | Once pushed, nothing to undo |
| 2026-12-19 | Kept upstream's 6 fixture PDFs in the repo (inherited history) | Upstream publishes them; the inherited tests need them; removing them means rewriting history | Ask, then delete `fixtures/*.pdf` in a commit (history keeps them) — see OWNER-TODO |
| 2026-12-19 | GPL-3.0-or-later, MIT notice kept ([ADR 0001](../adr/0001-license-gpl-3.md)) | SPEC.md §1 | New ADR |
| 2026-12-19 | Login model, no LAN bypass, no 2FA ([ADR 0002](../adr/0002-authentication-model.md)) | SPEC.md §7; owner isn't on the server's LAN | New ADR adding a bypass setting |
| 2026-12-19 | Audit log in 0.1 ([ADR 0003](../adr/0003-audit-log-in-foundation.md)) | SECURITY.md needs it from the start | — |
| 2026-12-19 | Quarter slots + half direction layout ([ADR 0004](../adr/0004-chart-storage.md)) | Addendum §2.1 | Migration downgrade to 0006 |
| 2026-12-19 | No setup code on first run ([ADR 0005](../adr/0005-first-run-admin-creation.md)) | Same as ReelHaven | New ADR |
| 2026-12-19 | Env prefix `STITCHHAVEN_`, data in `/config`, port 7373, DB file `stitchhaven.db` | Haven conventions (SPEC.md §4, §9) | Change `app/config.py` and the Dockerfile |
| 2026-12-19 | OpenAPI JSON for signed-in users only, no Swagger page | Swagger loads a CDN script (self-hosting rule, CSP) | Re-add `/api/docs` with self-hosted assets |
