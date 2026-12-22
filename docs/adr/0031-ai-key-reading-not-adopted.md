# 0031: Reading chart keys with an AI text model: measured, not adopted

- Status: accepted
- Date: 2026-12-21

## Context
SPEC §5.3 step 6 and §6 plan an optional AI text model (`glm-ocr` in Ollama) for
reading the key in photos and scans, "better on photos and small print" than the
bundled reader (RapidOCR, ADR 0022). Phase 0.10 part 3 was to add it. Extraction
heuristics are measured, never assumed, so it was measured first.

Test set: the 15 key pages (367 thread numbers) of the owner's designer PDFs, the true
numbers taken from the PDFs' text. Each page drawn as a 150 dpi scan, as a phone photo
(tilted, uneven light, blurred, JPEG) and as a hard photo (55 % size, more blur, JPEG
quality 60, about 900 × 1200 pixels).

| | Scan | Photo | Hard photo |
|---|---|---|---|
| Bundled reader | 362 / 367 (99 %) | 358 / 367 (98 %) | 329 / 367 (90 %) |
| `glm-ocr` (GPU) | – | – | 311 / 367 (85 %) |

The AI model found fewer rows, took up to 90 s on one page, and needs a graphics card.
All 11 wrong numbers from the bundled reader were fabric sizes on the key page ("14 ct",
"16 Count", "Aida 14") read as DMC threads 14, 16 and 18.

## Decision
- Don't add AI key reading. The bundled reader stays the only one.
- A number just before "ct" or "count", or just after "Aida", "evenweave", "linen" or
  "fabric", is a fabric count and never a key row. After this: 0 wrong numbers on all
  three sets, and the same rows found.
- The `glm-ocr` model setting stays (it's harmless and the spec lists it), but the
  guide says it isn't used.
- Still open in phase 0.10: asking the picture model about doubtful squares, and DINOv2
  symbol matching. Both get the same measurement first.

## Consequences
Key reading works the same with or without AI, on any server. Revisit if real phone
photos the bundled reader can't read turn up.
