"""HUD development preview; no robot interfaces. Isolated OS maintenance opt-in."""
from pathlib import Path
from threading import Lock
import logging
import asyncio

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.api.computing import snapshot
from app.api.network import snapshot as network_snapshot
from app.sessions.preview import PreviewAccess, Role
from app.sessions.maintenance import DeveloperMaintenance
from app.sessions.state import StateConnections
from app.protocol import ErrorCode, ProtocolError, encode_message, error_body, read_boot_id
from app.gateways.data_gateway import DataGateway, DataUnavailable, UnknownGroup

app = FastAPI(title="YORIK HUD development preview", docs_url=None, redoc_url=None, openapi_url=None)
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


access = PreviewAccess()
maintenance = DeveloperMaintenance()
state_connections = StateConnections()
SESSION_PATH = "/api/v1/development/session"
MAINTENANCE_PATH = "/api/v1/development/maintenance"
INFO_PATH = "/api/v1/info"
REGISTRY_PATH = "/api/v1/registry"
BACKEND_VERSION = "0.1.12-dev"


def versioned_error(code: ErrorCode, status: int) -> JSONResponse:
    return JSONResponse(error_body(code), status_code=status, headers={
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
    })


def denied(versioned: bool, code: ErrorCode, status: int) -> JSONResponse:
    # Preserve the legacy session/error shape for every existing Preview route.
    return versioned_error(code, status) if versioned else access.response(code.value, status)


@app.middleware("http")
async def preview_guard(request: Request, call_next):
    path = request.url.path
    versioned = path in (INFO_PATH, REGISTRY_PATH)
    if not access.allows_transport(request):
        return denied(versioned, ErrorCode.FORBIDDEN, 403)
    public = (request.method == "GET" and path in (SESSION_PATH, INFO_PATH)
              or request.method == "POST" and path in (SESSION_PATH + "/login", SESSION_PATH + "/logout", SESSION_PATH + "/observe"))
    maintenance_post = request.method == "POST" and path in (MAINTENANCE_PATH + "/authorize", MAINTENANCE_PATH + "/power", SESSION_PATH + "/developer")
    if (versioned and request.method != "GET") or (request.method not in ("GET", "HEAD") and not public and not maintenance_post):
        return denied(versioned, ErrorCode.FORBIDDEN, 403)
    if access.origin and path.startswith("/api/") and not public and not access.valid_session(request):
        return denied(versioned, ErrorCode.AUTH_REQUIRED, 401)
    # A02 admits Observer identity only. A03 must define the data allowlist before opening telemetry.
    if (access.origin and path.startswith("/api/") and not public and path != SESSION_PATH + "/developer"
            and access.role(request) not in (Role.INSPECTOR, Role.DEVELOPER)):
        return denied(versioned, ErrorCode.FORBIDDEN, 403)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get(SESSION_PATH)
async def session_state(request: Request):
    state = access.state(request)
    if state == "AUTH_REQUIRED":
        available = await public_storage_available()
        state = access.state(request)
        if state == "AUTH_REQUIRED":
            return JSONResponse({"state": state, "hardware_dispatch": False,
                                 "storage_available": available},
                                headers={"Cache-Control": "no-store"})
    return access.response(state, role=access.role(request))


@app.post(SESSION_PATH + "/observe")
async def preview_observe(request: Request):
    return access.observe(request)


@app.post(SESSION_PATH + "/developer")
async def developer_login(request: Request):
    return await access.authorize_developer(request)


@app.post(SESSION_PATH + "/login")
async def preview_login(request: Request):
    return await access.login(request)


@app.post(SESSION_PATH + "/logout")
async def preview_logout(request: Request):
    return access.logout(request)


@app.get(MAINTENANCE_PATH)
async def maintenance_status(request: Request):
    return maintenance.status(request, access)


@app.post(MAINTENANCE_PATH + "/authorize")
async def maintenance_authorize(request: Request):
    return await maintenance.authorize(request, access)


@app.post(MAINTENANCE_PATH + "/power")
async def maintenance_power(request: Request):
    return await maintenance.power(request, access)


@app.get("/api/v1/development/status")
async def development_status():
    return JSONResponse(
        {"mode": "DEVELOPMENT", "status": "REACHABLE", "backend_version": BACKEND_VERSION, "hardware_dispatch": False},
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


# Public availability only, never raw capacity or a second acquisition cache.
# Share one bounded wait across unauthenticated checks; a slow disk must not
# block the session event loop or spawn another probe after a timeout.
_public_storage_task: asyncio.Task | None = None


def _storage_available() -> bool | None:
    try:
        records = get_data_gateway().snapshot("storage")["records"]
        ids = ("system.storage.total", "system.storage.free", "system.storage.used")
        if tuple(r["id"] for r in records) != ids:
            return False
        if not all(r["source"] == "LIVE" and r["validity"] == "VALID"
                   and r["provenance"] == "REPORTED"
                   and type(r["value"]) is int and r["value"] >= 0 for r in records):
            return False
        total, free, used = (r["value"] for r in records)
        return total > 0 and free + used <= total
    except DataUnavailable:
        return False
    except Exception:
        # Optional diagnostic: fail closed without failing session confirmation.
        return None


async def public_storage_available() -> bool | None:
    global _public_storage_task
    if _public_storage_task is None or _public_storage_task.done():
        _public_storage_task = asyncio.create_task(asyncio.to_thread(_storage_available))
    try:
        return await asyncio.wait_for(asyncio.shield(_public_storage_task), timeout=0.25)
    except TimeoutError:
        return None


@app.websocket("/ws/v1/state")
async def state_socket(socket: WebSocket):
    await state_connections.serve(socket, access, get_data_gateway)


@app.get(INFO_PATH)
def robot_info():
    # Minimal metadata only. No Gateway access, authority or fabricated identity.
    return Response(encode_message("rest.info", {
        "robot_id": None,
        "boot_id": read_boot_id(),
        "backend_version": BACKEND_VERSION,
        "mode": "DEVELOPMENT",
        "hardware_dispatch": False,
    }), media_type="application/json")


@app.get(REGISTRY_PATH)
def data_registry():
    try:
        # Same Gateway and payload as the accepted legacy Preview route.
        return Response(encode_message("rest.registry", get_data_gateway().registry_payload()),
                        media_type="application/json")
    except DataUnavailable:
        return versioned_error(ErrorCode.DATA_UNAVAILABLE, 503)
    except ProtocolError as error:
        logging.getLogger(__name__).error("Preview registry envelope rejected: %s", error.code.value)
        return versioned_error(ErrorCode.DATA_UNAVAILABLE, 503)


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
