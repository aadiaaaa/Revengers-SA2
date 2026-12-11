"""Online centre relay: exposes ONLY the student-facing API of the central server to the centre LAN.

Students at the online centre connect to this relay; every request is forwarded to the
central server, which stays the single source of truth (exam state, answers, submissions,
incidents). Admin/trustee/setter APIs are never reachable through the relay.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.centre_node.exam_server import DESKTOP_ORIGINS

ALLOWED_PREFIXES = ("/api/health", "/api/auth/login", "/api/auth/logout", "/api/auth/me", "/api/auth/heartbeat", "/api/student/")
HOP_HEADERS = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "upgrade", "origin"}


def create_relay_app(upstream: str, centre: dict[str, Any]) -> FastAPI:
    upstream = upstream.rstrip("/")
    app = FastAPI(title="VAYRON Online Centre Relay", docs_url=None, redoc_url=None)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=DESKTOP_ORIGINS,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    client = httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0))
    state: dict[str, Any] = {"last_ok": None, "last_error": None, "forwarded": 0}

    @app.get("/api/node/status")
    async def node_status():
        reachable = False
        try:
            r = await client.get(f"{upstream}/api/health")
            reachable = r.status_code < 500
        except httpx.HTTPError as exc:
            state["last_error"] = str(exc)
        return {"mode": "online-centre", "centre": centre, "upstream": upstream,
                "upstream_reachable": reachable, **state}

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PATCH"])
    async def forward(path: str, request: Request):
        full = f"/api/{path}"
        if not full.startswith(ALLOWED_PREFIXES):
            return JSONResponse(status_code=403, content={"detail": "Not available through the centre relay."})
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_HEADERS}
        headers["X-Forwarded-For"] = request.client.host if request.client else "unknown"
        headers["X-GhostPaper-Centre"] = str(centre.get("code", ""))
        try:
            r = await client.request(request.method, f"{upstream}{full}", params=request.query_params,
                                     content=await request.body(), headers=headers)
        except httpx.HTTPError as exc:
            state["last_error"] = f"{datetime.now(timezone.utc).isoformat()} {exc}"
            return JSONResponse(status_code=503, content={
                "detail": "Central server unreachable from the online centre. Your answers are kept locally "
                          "and will sync when the connection returns."})
        state["last_ok"] = datetime.now(timezone.utc).isoformat()
        state["forwarded"] += 1
        out_headers = {k: v for k, v in r.headers.items()
                       if k.lower() not in HOP_HEADERS | {"content-encoding", "access-control-allow-origin",
                                                         "access-control-allow-credentials", "vary"}}
        return Response(content=r.content, status_code=r.status_code, headers=out_headers)

    @app.on_event("shutdown")
    async def _close():
        await client.aclose()

    return app
