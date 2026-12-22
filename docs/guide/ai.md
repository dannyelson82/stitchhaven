# AI (optional)

StitchHaven works fully without AI. If you run your own AI server at home (for example
Ollama on your Unraid server), StitchHaven can ask it for suggestions. The AI never
changes a chart by itself: its answers are marked **AI · experimental** and are only
suggestions.

Your pictures stay on your own network. StitchHaven refuses AI servers on the internet
unless an admin turns on **Allow cloud providers**.

## Set it up (admins)

1. Open **Settings** and scroll to **AI (optional)**.
2. Under **AI server**, tap **Ollama** (or **OpenAI-compatible** for LM Studio,
   llama.cpp server, vLLM or LocalAI).
3. In **Server address**, type your AI server's address, for example
   `http://your-server:11434` for Ollama.
4. Leave **Picture model** and **Text-reading model** as they are, unless you know you
   want others (see the list below).
5. Tap **Save**.
6. Tap **Check connection**. It should say **Connected** and **Both chosen models are
   ready**. If a model is **Not on the server yet**, tap **Download** next to it (Ollama
   only), wait a few minutes, then tap **Check connection** again.
7. Tap **Test on a sample**. After a short wait (the first answer can take a minute
   while the model loads), a few suggestions about a small drawn picture appear.

To turn AI off, tap **Off** under **AI server** and tap **Save**.

## Ask for suggestions in Create

1. Make your versions in **Create** as usual.
2. Pick a version, then tap **Ask AI for suggestions** under the quality report.
3. After a few seconds, up to five suggestions appear. The little 3 × 3 square shows
   which part of the picture each one is about.
4. To act on one, use **Back** (for example to change the size or the number of
   colours), **Fix confetti**, or **Touch up first**.

The AI can be wrong. It may ask for things cross stitch can't do, or miss problems.

## Models we've tested

| Role | Model | Size | Licence | Notes |
|---|---|---|---|---|
| Picture model | `qwen3-vl:4b-instruct` | 3.3 GB | Apache 2.0 | Default. 4–9 s per review on a 12 GB graphics card. |
| Picture model | `qwen3-vl:8b-instruct` | about 6 GB | Apache 2.0 | Needs more graphics memory. |
| Text-reading model | `glm-ocr` | about 2.5 GB | MIT | Not used. We tested it for reading chart keys and StitchHaven's built-in reader did better, so you don't need to download it. |

Use the **instruct** editions. The plain `qwen3-vl:4b` is a "thinking" edition: it is
much slower and StitchHaven can't use its answers.
