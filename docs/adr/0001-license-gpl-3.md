# 0001: License StitchHaven under GPL-3.0-or-later

- Status: accepted
- Date: 2026-12-19

## Context
StitchHaven is a fork of CrossStitchHelper (MIT). The other Haven apps (ReelHaven,
BackupHaven) are GPL-3.0-or-later. CrossStitchHelper already depends on PyMuPDF, which
is AGPL-3.0. SPEC.md §1 and §2 ask for GPL-3.0-or-later for new code and the project as
a whole, with the inherited MIT notice kept.

## Decision
- `LICENSE` is the GPL-3.0 text. The project as a whole is GPL-3.0-or-later.
- The original MIT licence is kept in `LICENSE-CrossStitchHelper-MIT` and referenced
  from `NOTICE`; it still covers the inherited code (MIT allows relicensing the
  combined work as long as the notice is kept).
- PyMuPDF stays. The Docker image therefore carries AGPL terms (network users must be
  able to get the source); the repository is public, so this is already true.
  `NOTICE` says so.

## Consequences
- We can use MIT, BSD, ISC, Apache-2.0, LGPL, GPL-3.0 and AGPL-3.0 dependencies.
- We cannot include GPL-2.0-only code.
- If AGPL ever becomes a problem, pdfplumber/pdfminer.six (MIT) can replace PyMuPDF for
  extraction and pypdfium2 or pdf.js for rendering.
- Upstream fixes from CrossStitchHelper can still be merged (MIT into GPL is fine);
  our changes can only go back upstream if we offer them under MIT ourselves, which
  is fine for small parser fixes we write.
