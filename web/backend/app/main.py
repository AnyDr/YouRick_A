"""Loopback-only HUD development preview; no robot interfaces."""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.computing import snapshot

app = FastAPI(title="YORIK HUD development preview", docs_url=None, redoc_url=None, openapi_url=None)
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


@app.middleware("http")
async def local_preview_only(request: Request, call_next):
    if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
        return JSONResponse({"detail": "Local development preview only"}, status_code=403)
    return await call_next(request)


@app.get("/api/v1/development/status")
async def development_status():
    return JSONResponse(
        {"mode": "DEVELOPMENT", "status": "REACHABLE", "backend_version": "0.0.1-dev", "hardware_dispatch": False},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/v1/development/computing")
def development_computing():
    return JSONResponse(snapshot(), headers={"Cache-Control": "no-store"})


if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
else:
    @app.get("/")
    async def missing_build():
        return JSONResponse({"detail": "Build web/frontend first: npm run build"}, status_code=503)
