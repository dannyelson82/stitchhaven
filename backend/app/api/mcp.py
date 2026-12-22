"""StitchHaven (ADR 0035): the MCP endpoint, ``POST /mcp``.

Model Context Protocol over "streamable HTTP", in its simplest form: every request is
one JSON-RPC message (or a batch) and gets a plain JSON answer; no event stream and no
server-side session. Signed in with the person's own API key (``Authorization: Bearer``),
so the tools see only their charts (ADR 0034). Tools are in ``app/mcp/tools.py``.
"""

from __future__ import annotations

import inspect
import logging
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session

from app.auth.deps import UserDep
from app.config import get_settings
from app.db import get_session
from app.mcp.tools import BY_NAME, TOOLS, Context, ToolError, text

router = APIRouter(tags=["mcp"])
log = logging.getLogger(__name__)

PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
INSTRUCTIONS = """StitchHaven keeps the person's cross-stitch charts.
- To make a chart from a picture: stitchhaven_create_from_image, then
  stitchhaven_suggest_fabrics, stitchhaven_make_versions (look at the pictures and
  reports), then stitchhaven_start_chart with the best version.
- To change a chart: stitchhaven_get_chart for its key, stitchhaven_view_chart to see it
  (zoom with x, y, width, height), stitchhaven_read_cells for exact squares, then
  stitchhaven_edit_chart. Look again after editing.
- Squares are (x, y) from the top left, starting at 0. Backstitch goes between square
  corners. Colours are key numbers or thread numbers like "DMC 310".
- Stitched progress is precious: never pass allow_progress_loss without asking."""


def _result(id_: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _error(id_: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


async def _call(ctx: Context, params: dict[str, Any]) -> dict[str, Any]:
    tool = BY_NAME.get(str(params.get("name")))
    if tool is None:
        raise LookupError(f"Unknown tool {params.get('name')!r}.")
    args = params.get("arguments") or {}
    if not isinstance(args, dict):
        return {"content": [text("arguments must be an object.")], "isError": True}
    try:
        if inspect.iscoroutinefunction(tool.handler):
            content = await tool.handler(ctx, args)
        else:
            content = await run_in_threadpool(tool.handler, ctx, args)
    except ToolError as error:
        ctx.session.rollback()
        return {"content": [text(str(error))], "isError": True}
    except (TypeError, ValueError) as error:
        ctx.session.rollback()
        return {"content": [text(f"Bad arguments: {error}")], "isError": True}
    return {"content": content, "isError": False}


async def _handle(ctx: Context, message: Any) -> dict[str, Any] | None:
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _error(None, -32600, "Not a JSON-RPC 2.0 message.")
    method = message.get("method")
    id_ = message.get("id")
    if "id" not in message:
        return None  # a notification (initialized, cancelled, ...): nothing to answer
    params = message.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        return _result(
            id_,
            {
                "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "stitchhaven", "version": get_settings().app_version},
                "instructions": INSTRUCTIONS,
            },
        )
    if method == "ping":
        return _result(id_, {})
    if method == "tools/list":
        return _result(id_, {"tools": [tool.listing() for tool in TOOLS]})
    if method == "tools/call":
        try:
            return _result(id_, await _call(ctx, params))
        except LookupError as error:
            return _error(id_, -32602, str(error))
    return _error(id_, -32601, f"Method {method!r} isn't offered.")


def _same_origin(request: Request) -> bool:
    """Refuse other web pages (DNS rebinding): a browser always sends Origin."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    return urlsplit(origin).netloc == request.headers.get("host", "")


@router.post("/mcp", summary="MCP endpoint for AI agents (JSON-RPC)")
async def mcp(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    principal: UserDep,
) -> Response:
    if not _same_origin(request):
        return JSONResponse(_error(None, -32600, "Cross-origin requests aren't allowed."), 403)
    try:
        payload = await request.json()
    except ValueError:
        return JSONResponse(_error(None, -32700, "Not JSON."), 400)
    ctx = Context(session, principal)
    if isinstance(payload, list):
        answers = [a for a in [await _handle(ctx, m) for m in payload] if a is not None]
        return JSONResponse(answers) if answers else Response(status_code=202)
    answer = await _handle(ctx, payload)
    return JSONResponse(answer) if answer is not None else Response(status_code=202)


@router.get("/mcp", include_in_schema=False)
def mcp_stream(_principal: UserDep) -> Response:
    """No server-to-agent event stream (allowed by the protocol)."""
    return Response(status_code=405, headers={"Allow": "POST"})
