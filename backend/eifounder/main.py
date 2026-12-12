import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Receive, Scope, Send

from . import auth, businesses
from .builder.documents import router as documents_router
from .builder.routes import router as builder_router
from .db import DB
from .founder.routes import router as founder_router
from .release.routes import router as release_router
from .research.routes import router as research_router
from .research.validation import router as validation_router

MAX_BODY_BYTES = 16 * 1024
logger = logging.getLogger("eifounder")


def error(code: str, status: int) -> JSONResponse:
    return JSONResponse({"detail": code}, status, headers={"Cache-Control": "no-store"})


class RequestPolicy:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive)
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            if request.headers.get("x-eifounder-request") != "1" or request.headers.get(
                "sec-fetch-site"
            ) in {"cross-site", "same-site"}:
                await error("request_rejected", 403)(scope, receive, send)
                return
            media_type = request.headers.get("content-type", "").split(";", 1)[0].strip()
            if media_type != "application/json":
                await error("invalid_input", 415)(scope, receive, send)
                return
            body = bytearray()
            try:
                async for chunk in request.stream():
                    if len(body) + len(chunk) > MAX_BODY_BYTES:
                        await error("payload_too_large", 413)(scope, receive, send)
                        return
                    body.extend(chunk)
            except ClientDisconnect:
                return

            first = True

            async def replay():
                nonlocal first
                if first:
                    first = False
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            receive_for_app = replay
        else:
            receive_for_app = receive

        started = False

        async def send_no_cache(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                cache = next(
                    (
                        value
                        for name, value in message.get("headers", [])
                        if name.lower() == b"cache-control" and value == b"no-store, no-transform"
                    ),
                    b"no-store",
                )
                message["headers"] = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() != b"cache-control"
                ] + [(b"cache-control", cache)]
            await send(message)

        try:
            await self.app(scope, receive_for_app, send_no_cache)
        except Exception as exc:
            # Avoid tracebacks containing request data, SQL parameters, or connection settings.
            logger.error("Unhandled API error (%s)", type(exc).__name__)
            if not started:
                await error("unavailable", 500)(scope, receive, send)


app = FastAPI(title="EiFounder API", version="1.0", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(RequestPolicy)
app.include_router(auth.router, prefix="/api/v1")
app.include_router(businesses.router, prefix="/api/v1")
app.include_router(founder_router, prefix="/api/v1")
app.include_router(research_router, prefix="/api/v1")
app.include_router(validation_router, prefix="/api/v1")
app.include_router(builder_router, prefix="/api/v1")
app.include_router(documents_router, prefix="/api/v1")
app.include_router(release_router, prefix="/api/v1")


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, _exc: RequestValidationError) -> JSONResponse:
    return error("invalid_input", 422)


@app.get("/api/v1/health")
def health(db: DB) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}
