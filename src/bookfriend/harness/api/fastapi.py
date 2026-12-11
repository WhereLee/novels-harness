"""FastAPI adapters for the harness projection API and mux."""

from __future__ import annotations

from typing import Callable

from fastapi import APIRouter, FastAPI, HTTPException, WebSocket
from fastapi.responses import JSONResponse

from .controller import HarnessSessionService, ServiceError
from .mux import MuxConnection

PrincipalResolver = Callable[[WebSocket], str]


def _default_principal(websocket: WebSocket) -> str:
    return websocket.query_params.get("principal", "owner")


def create_router(
    service: HarnessSessionService,
    principal_resolver: PrincipalResolver | None = None,
) -> APIRouter:
    router = APIRouter()
    resolve = principal_resolver or _default_principal

    @router.get("/api/harness/sessions/{session_id}")
    def session_snapshot(session_id: str) -> JSONResponse:
        try:
            return JSONResponse(service.snapshot(session_id))
        except ServiceError as error:
            raise HTTPException(status_code=404, detail=error.message) from None

    @router.get("/api/harness/sessions/{session_id}/pages")
    def session_page(
        session_id: str, afterSeq: int = 0
    ) -> JSONResponse:
        try:
            return JSONResponse(
                service.read_page(session_id, afterSeq)
            )
        except ServiceError as error:
            status = 409 if error.code == "STALE_CURSOR" else 404
            raise HTTPException(status_code=status, detail=error.message) from None

    @router.websocket("/api/remote.mux")
    async def remote_mux(websocket: WebSocket) -> None:
        await websocket.accept()
        connection = MuxConnection(service, principal=resolve(websocket))
        while True:
            try:
                frame = await websocket.receive_json()
            except Exception:
                break
            outgoing = connection.handle(frame)
            outgoing.extend(connection.emit_all())
            for item in outgoing:
                await websocket.send_json(item)

    return router


def create_app(
    service: HarnessSessionService,
    principal_resolver: PrincipalResolver | None = None,
) -> FastAPI:
    app = FastAPI(title="BookFriend Harness API")
    app.include_router(create_router(service, principal_resolver))
    return app


__all__ = ["PrincipalResolver", "create_app", "create_router"]
