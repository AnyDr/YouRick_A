"""Read-only HUD development preview; no robot interfaces."""
from pathlib import Path
from threading import Lock
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.computing import snapshot
from app.api.network import snapshot as network_snapshot
from app.sessions.preview import PreviewAccess
from app.gateways.data_gateway import DataGateway, DataUnavailable, UnknownGroup

app = FastAPI(title="YORIK HUD development preview", docs_url=None, redoc_url=None, openapi_url=None)
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


access = PreviewAccess()
SESSION_PATH = "/api/v1/development/session"


@app.middleware("http")
async def preview_guard(request: Request, call_next):
    if not access.allows_transport(request):
        return access.response("FORBIDDEN", 403)
    path = request.url.path
    public = (request.method == "GET" and path == SESSION_PATH
              or request.method == "POST" and path in (SESSION_PATH + "/login", SESSION_PATH + "/logout"))
    if request.method not in ("GET", "HEAD") and not public:
        return access.response("FORBIDDEN", 403)
    if access.origin and path.startswith("/api/") and not public and not access.valid_session(request):
        return access.response("AUTH_REQUIRED", 401)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get(SESSION_PATH)
async def session_state(request: Request):
    return access.response(access.state(request))


@app.post(SESSION_PATH + "/login")
async def preview_login(request: Request):
    return await access.login(request)


@app.post(SESSION_PATH + "/logout")
async def preview_logout(request: Request):
    return access.logout(request)


@app.get("/api/v1/development/status")
async def development_status():
    return JSONResponse(
        {"mode": "DEVELOPMENT", "status": "REACHABLE", "backend_version": "0.1.11-dev", "hardware_dispatch": False},
        headers={"Cache-Control": "no-store"},
    )


@app.get("/api/v1/development/computing")
def development_computing():
    return JSONResponse(snapshot(), headers={"Cache-Control": "no-store"})


@app.get("/api/v1/development/network")
def development_network():
    return JSONResponse(network_snapshot(), headers={"Cache-Control": "no-store"})


# Lazy one-time initialization: invalid fixture/registry disables only the new API.
_gateway_lock = Lock()
_gateway_attempted = False
_gateway: DataGateway | None = None


def get_data_gateway():
    global _gateway, _gateway_attempted
    with _gateway_lock:
        if not _gateway_attempted:
            _gateway_attempted = True
            try:
                _gateway = DataGateway()
            except Exception:
                logging.getLogger(__name__).exception("Preview data gateway initialization failed")
        if _gateway is None:
            raise DataUnavailable("Data gateway unavailable")
        return _gateway


@app.get("/api/v1/development/data/registry")
def development_data_registry():
    try:
        return JSONResponse(get_data_gateway().registry_payload())
    except DataUnavailable:
        return JSONResponse({"error": {"code": "DATA_UNAVAILABLE"}}, status_code=503)


@app.get("/api/v1/development/data/snapshot/{group}")
def development_data_snapshot(group: str):
    try:
        return JSONResponse(get_data_gateway().snapshot(group))
    except UnknownGroup:
        return JSONResponse({"error": {"code": "UNKNOWN_DATA_GROUP"}}, status_code=404)
    except DataUnavailable:
        return JSONResponse({"error": {"code": "DATA_UNAVAILABLE"}}, status_code=503)

if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
else:
    @app.get("/")
    async def missing_build():
        return JSONResponse({"detail": "Build web/frontend first: npm run build"}, status_code=503)
