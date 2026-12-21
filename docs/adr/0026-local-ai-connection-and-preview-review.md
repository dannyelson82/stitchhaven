# 0026: Local AI connection and "Review my preview"

- Status: accepted
- Date: 2026-12-21

## Context
Phase 0.10 brings in optional local AI (SPEC §6, addendum §4.5). The owner's Ollama on
the home server is running again and already has `qwen3-vl` and `glm-ocr`. SPEC §6 asked
to copy PlanHaven's provider interface, but PlanHaven's AI code is the other direction
(AI apps calling PlanHaven over MCP); it has no client for a model server.

Measured on the owner's 12 GB card: the plain `qwen3-vl:4b` is a "thinking" edition. It
ignores Ollama's `think: false`, took 23–170 s, and often returned thinking with an empty
answer. `qwen3-vl:4b-instruct` answered the same review in 4–9 s.

## Decision
- **Own small client** (`app/ai/provider.py`): Ollama (`/api/chat`) and any
  OpenAI-compatible server (`/v1/chat/completions`). Answers are JSON that follows a
  schema, with pictures attached. Servers outside the local network and Tailscale are
  refused unless an admin turns on **Allow cloud providers** (SPEC §6 rule 2).
- **Settings** are server-wide. `STITCHHAVEN_AI_*` (already in the Unraid template)
  give the defaults; **Settings → AI** (admins) wins. It offers **Check connection**,
  **Download** for a missing model (Ollama only, in the background), and **Test on a
  sample** (a drawn picture, never a user's).
- **Prompts** live in `app/ai/prompts/` as `<name>.v<N>.txt` with a JSON schema next to
  them. Answers are cached by picture, chart, prompt version, model and wording
  (`<data>/ai-cache`).
- **Tests** replay a real answer recorded on the drawn sample
  (`tests/fixtures/ai/`). CI never calls a model.
- **Default picture model:** `qwen3-vl:4b-instruct`. `glm-ocr` stays the text model,
  for reading keys in a later chunk.
- **Review my preview** (Create, **Ask AI for suggestions**): the model sees the
  picture, the chart drawn as flat squares (with outlines), and its facts (size,
  colours, fabric, faces, outlines). It returns up to 5 suggestions, each with a kind
  and one of nine areas (or the whole picture), in the screen's language. Anything off
  the schema is dropped or set to "other"/"whole picture". Suggestions are labelled
  **AI · experimental** with the model's name, and never change the chart
  (SPEC §6 rule 3).

## Consequences
- With AI off, nothing changes: no AI button, no network calls.
- On the owner's cartoon the review found real losses (whiskers, the mug's steam,
  lettering) in 4.4 s. It can also ask for things cross stitch can't do; the screen
  says so.
- The owner's server has `qwen3-vl:4b` (the thinking edition), not the instruct one.
  **Check connection** shows it as missing, with a **Download** button.
- Next chunks of phase 0.10: subject finder and background removal for Create; AI
  reading of chart keys (`glm-ocr`) and doubtful squares in imports.

## Undo
Remove `app/ai/`, `app/api/ai.py` and its two routers in `app/main.py`, the review route
in `app/api/create.py`, and the AI panel and button in the web app.
