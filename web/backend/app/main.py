"""Read-only HUD development preview; no robot interfaces."""
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.computing import snapshot
from app.api.network import snapshot as network_snapshot
from app.sessions.preview import PreviewAccess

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


if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
else:
    @app.get("/")
    async def missing_build():
        return JSONResponse({"detail": "Build web/frontend first: npm run build"}, status_code=503)
