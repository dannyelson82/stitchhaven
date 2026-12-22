# 0035: MCP endpoint with full Create and editor access

- Status: accepted
- Date: 2026-12-22

## Context
SPEC §"Optional, later phase" asks for an MCP endpoint at `/mcp` with `stitchhaven_`
tools (list charts, progress, stats, import status) "using PlanHaven's OAuth approach".
The owner widened it: "Make sure the mcp endpoint gives full access to the editor so an
agent can create and edit a pattern/chart from an image."

The browser editor does its painting in the page and saves the whole chart
(`PUT /api/patterns/{id}/chart`). An agent can't drive that screen, so it needs the
editing steps on the server.

## Decision
- **Transport:** MCP "streamable HTTP" in its simplest allowed form: `POST /mcp`, one
  JSON-RPC message or a batch, plain JSON answers, no event stream (`GET` gives 405)
  and no server session. We wrote it ourselves (`app/api/mcp.py`, about 150 lines)
  instead of adding the `mcp` package: we only need `initialize`, `ping`, `tools/list`
  and `tools/call`, and this way the endpoint fits our own sign-in and database session.
- **Sign-in:** the person's own API key (ADR 0034) as `Authorization: Bearer`. The
  router is protected by `require_user` like every other one, so tools see only that
  person's charts. A request with an `Origin` from another site is refused.
  **Not done: OAuth.** It's only needed for connectors added on the claude.ai website,
  which connect from the internet; StitchHaven stays on the LAN and Tailscale. Agents
  on your own machines (Claude Code, Claude Desktop with a local bridge, local models)
  send the key as a header. OAuth can follow if the owner wants it.
- **Tools** (`app/mcp/tools.py`) call the same functions as the web routes, so the
  checks, the audit log (`pattern.edited`) and the progress rule are the same:
  - Reading: `list_charts`, `get_chart` (key, fabric, progress), `chart_activity`
    (stats), `import_status` (watch folder), `view_chart` (PNG of all or part, with
    square numbers), `read_cells` (exact squares as text), `find_threads`.
  - Create, like the Create screen: `create_from_image` (base64 picture),
    `find_subject`, `list_fabrics`, `suggest_fabrics`, `make_versions` (a picture and
    report per version), `fix_confetti`, `start_chart`.
  - Editor: `edit_chart` runs a list of operations (paint, rect, fill, replace, rows,
    half, backstitch, knots, add/remove thread, symbol) as pure functions
    (`app/mcp/edits.py`), then saves through the editor's own save. `new_chart` starts
    an empty chart to draw on.
- **Progress is never lost silently:** `edit_chart` first counts. If stitched squares
  would lose their marks, it saves nothing and says so, unless `allow_progress_loss`
  is set; the server instructions tell agents to ask the person first.
- Pictures go in as base64 only: StitchHaven never fetches a URL for an agent.
- AI review of a version (`/review`) isn't offered: the agent is the reviewer.
  Deleting charts and designs isn't offered either (not asked for; it stays in the app).

## Consequences
An agent can turn a picture into a chart and edit it with nothing but the API key. The
editing operations are tested as pure functions (`tests/test_mcp_edits.py`) and the
whole path over HTTP (`tests/test_mcp.py`).
