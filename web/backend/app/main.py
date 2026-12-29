"""HUD development preview; no direct physical command dispatch."""
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
import logging
import os
import asyncio

from fastapi import FastAPI, Request, WebSocket
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.sessions.preview import PreviewAccess, Role, json_object
from app.sessions.native_ownership import NativeOwnership, canonical
from app.sessions.permissions import observer_rest_allowed, registry_view, snapshot_view
from app.sessions.maintenance import DeveloperMaintenance
from app.sessions.network_management import NetworkManagement
from app.sessions.state import StateConnections
from app.sessions.control import ControlConnections
from app.protocol import ErrorCode, ProtocolError, encode_message, error_body, read_boot_id
from app.gateways.data_gateway import DataGateway, DataUnavailable, UnknownGroup, SDH_PRODUCERS
from app.data_registry import load_registry
from app.gateways.media_gateway import MEDIA_PREFIX, MediaGateway
from app.gateways.capture_gateway import CAPTURE_STATUS_PREFIX, CaptureGateway
from app.gateways.preview_gateway import PreviewGateway
from app.gateways.preview_video import PreviewVideoMiddleware
from app.gateways.logger_gateway import LoggerGateway, LoggerUnavailable, parse_cursor
from app.gateways.logger_events import WebEvents
from vision.capture_authority import uuid4_id, sch_request_id

@asynccontextmanager
async def lifespan(_app):
    native_watch = None
    _app.state.native_failed = False
    try:
        control_events.start()
        if access.native is not None:
            await access.native.start()
            native_watch = asyncio.create_task(watch_native(access.native))
        preview_gateway.start()
        try:
            get_data_gateway()  # starts reader; never waits for SDH readiness
        except DataUnavailable:
            pass  # diagnostic source failure must not stop Web startup
        yield
    finally:
        if native_watch is not None:
            native_watch.cancel()
            await asyncio.gather(native_watch, return_exceptions=True)
        if access.native is not None:
            access.native.retire()
        try:
            await preview_gateway.close()
        finally:
            try:
                await capture_gateway.close()
            finally:
                try:
                    await asyncio.to_thread(close_data_gateway)
                finally:
                    await asyncio.to_thread(control_events.close)


async def watch_native(native):
    # Source-driven visibility and independent liveness, not status polling.
    try:
        await native.watch(lambda view: control_connections.notice(view, access))
    finally:
        native.retire()
        control_connections.source_lost()
        app.state.native_failed = True


app = FastAPI(title="YORIK HUD development preview", docs_url=None, redoc_url=None,
              openapi_url=None, lifespan=lifespan)
DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


native_ownership = NativeOwnership.from_environment()
state_connections = StateConnections()
maintenance = DeveloperMaintenance()
network_management = NetworkManagement()
# Direct BENCH command/query handoff is retired. R03/R04 define the
# authorized execution and durable read path; stale environment cannot enable it.
capture_gateway = CaptureGateway(None, media_root=None)
def live_preview_access():
    if os.environ.get("YORIK_SCH_NAMESPACE") != "LIVE":
        return None
    from libraries.ycl.transport import SharedAccess
    return SharedAccess(int(os.environ["YORIK_VISION_PREVIEW_UID"]), int(os.environ["YORIK_VISION_PREVIEW_GID"])) if os.environ.get("YORIK_VISION_PREVIEW_UID") else None

preview_gateway = PreviewGateway(os.environ.get("YORIK_PREVIEW_SOCKET"),
                                 capture_socket=os.environ.get("YORIK_VISION_SOCKET"), live_access=live_preview_access())
control_events = WebEvents(os.environ.get("YORIK_SCH_NAMESPACE") == "LIVE" and
                           os.environ.get("YORIK_LOGGER_WEB_ENABLED") == "1")
control_connections = ControlConnections(state_connections, events=control_events)
access = PreviewAccess(native=native_ownership)
SESSION_PATH = "/api/v1/development/session"
MAINTENANCE_PATH = "/api/v1/development/maintenance"
NETWORK_MANAGEMENT_PATH = "/api/v1/development/network-management"
INFO_PATH = "/api/v1/info"
REGISTRY_PATH = "/api/v1/registry"
EVENTS_PATH = "/api/v1/events"
BACKEND_VERSION = "0.1.17-dev"
logger_gateway = LoggerGateway(
    int(os.environ.get("YORIK_LOGGER_OWNER_UID", "0")),
    int(os.environ.get("YORIK_LOGGER_READ_GID", "0")),
) if os.environ.get("YORIK_SCH_NAMESPACE") == "LIVE" else LoggerGateway()
media_socket = os.environ.get("YORIK_MEDIA_SOCKET") if os.environ.get("YORIK_SCH_NAMESPACE")=="LIVE" else None
if media_socket:
    from libraries.ycl.transport import SharedAccess
    media_access = SharedAccess(int(os.environ["YORIK_MEDIA_UID"]), int(os.environ["YORIK_MEDIA_GID"]))
else:
    media_access = None
media_gateway = MediaGateway(os.environ.get("YORIK_MEDIA_ROOT"),media_socket=media_socket,media_access=media_access)


def versioned_error(code: ErrorCode, status: int) -> JSONResponse:
    return JSONResponse(error_body(code), status_code=status, headers={
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
    })


def denied(versioned: bool, code: ErrorCode, status: int) -> JSONResponse:
    # Preserve the legacy session/error shape for every existing Preview route.
    return versioned_error(code, status) if versioned else access.response(code.value, status)


PROGRAM_MODE_PATH = "/api/v1/development/program/mode"

@app.middleware("http")
async def preview_guard(request: Request, call_next):
    path = request.url.path
    media_path = path == MEDIA_PREFIX or path.startswith(MEDIA_PREFIX + "/")
    capture_path = path == CAPTURE_STATUS_PREFIX or path.startswith(CAPTURE_STATUS_PREFIX + "/")
    versioned = media_path or capture_path or path in (INFO_PATH, REGISTRY_PATH, EVENTS_PATH)
    if not access.allows_transport(request):
        return denied(versioned, ErrorCode.FORBIDDEN, 403)
    public = (request.method == "GET" and path in (SESSION_PATH, INFO_PATH)
              or request.method == "POST" and path in (SESSION_PATH + "/login", SESSION_PATH + "/logout", SESSION_PATH + "/observe"))
    maintenance_post = request.method == "POST" and path in (MAINTENANCE_PATH + "/authorize", MAINTENANCE_PATH + "/power", SESSION_PATH + "/developer", NETWORK_MANAGEMENT_PATH + "/switch", NETWORK_MANAGEMENT_PATH + "/confirm", PROGRAM_MODE_PATH)
    if (versioned and request.method != "GET") or (request.method not in ("GET", "HEAD") and not public and not maintenance_post):
        return denied(versioned, ErrorCode.FORBIDDEN, 403)
    protected = media_path or capture_path or path == EVENTS_PATH or bool(access.origin and path.startswith("/api/") and not public)
    if protected and not access.valid_session(request):
        return denied(versioned, ErrorCode.AUTH_REQUIRED, 401)
    role = access.role(request) if protected else None
    if protected and path != SESSION_PATH + "/developer":
        if role not in (Role.INSPECTOR, Role.DEVELOPER) and not (
                role == Role.OBSERVER and observer_rest_allowed(request.method, path)):
            return denied(versioned, ErrorCode.FORBIDDEN, 403)
    response = await call_next(request)
    # A read that finishes after session revocation must not expose old authority.
    if protected and request.method in ("GET", "HEAD") and (role is None or access.role(request) != role):
        return denied(versioned, ErrorCode.AUTH_REQUIRED, 401)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


# Outer pure ASGI endpoint: direct bounded send, no generic middleware buffering.
app.add_middleware(PreviewVideoMiddleware, get_access=lambda: access,
                   get_gateway=lambda: preview_gateway)

@app.get(SESSION_PATH)
async def session_state(request: Request):
    state = access.state(request)
    if state == "AUTH_REQUIRED":
        available = await public_storage_available()
        try:
            cameras = get_data_gateway().camera_availability()
        except Exception:
            cameras = {"inspection":"UNKNOWN","course":"UNKNOWN","ready":None}
        state = access.state(request)
        if state == "AUTH_REQUIRED":
            return JSONResponse({"state": state, "hardware_dispatch": False,
                                 "storage_available": available, "camera_availability":cameras},
                                headers={"Cache-Control": "no-store"})
    return access.response(state, role=access.role(request))


@app.post(SESSION_PATH + "/observe")
async def preview_observe(request: Request):
    return await access.observe(request)


@app.post(SESSION_PATH + "/developer")
async def developer_login(request: Request):
    return await access.authorize_developer(request)


@app.post(SESSION_PATH + "/login")
async def preview_login(request: Request):
    return await access.login(request)


@app.post(SESSION_PATH + "/logout")
async def preview_logout(request: Request):
    return await access.logout(request)


@app.get(MAINTENANCE_PATH)
async def maintenance_status(request: Request):
    return maintenance.status(request, access)


@app.post(MAINTENANCE_PATH + "/authorize")
async def maintenance_authorize(request: Request):
    return await maintenance.authorize(request, access)


@app.post(MAINTENANCE_PATH + "/power")
async def maintenance_power(request: Request):
    return await maintenance.power(request, access)


@app.get(NETWORK_MANAGEMENT_PATH)
async def network_management_status(request: Request):
    return network_management.status(request, access)


@app.post(NETWORK_MANAGEMENT_PATH + "/switch")
async def network_management_switch(request: Request):
    return await network_management.action(request, access, "switch")


@app.post(NETWORK_MANAGEMENT_PATH + "/confirm")
async def network_management_confirm(request: Request):
    return await network_management.action(request, access, "confirm")


@app.get("/api/v1/development/status")
async def development_status():
    return JSONResponse(
        {"mode": "DEVELOPMENT", "status": "REACHABLE", "backend_version": BACKEND_VERSION, "hardware_dispatch": False},
        headers={"Cache-Control": "no-store"},
    )


# Lazy one-time initialization: invalid fixture/registry disables only the new API.
_gateway_lock = Lock()
_gateway_attempted = False
_gateway: DataGateway | None = None


def close_data_gateway():
    global _gateway, _gateway_attempted
    with _gateway_lock:
        if _gateway is not None:
            _gateway.close()  # do not admit replacement before old reader stops
        _gateway = None
        _gateway_attempted = False


def get_data_gateway():
    global _gateway, _gateway_attempted
    with _gateway_lock:
        if not _gateway_attempted:
            _gateway_attempted = True
            try:
                from app.gateways.sdh_consumer import configured_consumer
                registry = load_registry()
                gateway = DataGateway(registry=registry, sdh_consumer=configured_consumer(
                    registry, SDH_PRODUCERS, os.environ))
                gateway.start()
                _gateway = gateway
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
        records = get_data_gateway().storage_observation()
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


@app.websocket("/ws/v1/control")
async def control_socket(socket: WebSocket):
    await control_connections.serve(socket, access)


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
def data_registry(request: Request):
    try:
        # Same Gateway and payload as the accepted legacy Preview route.
        role = access.role(request)
        if access.origin and role is None:
            return versioned_error(ErrorCode.AUTH_REQUIRED, 401)
        return Response(encode_message("rest.registry", registry_view(get_data_gateway().registry_payload(), role)),
                        media_type="application/json")
    except DataUnavailable:
        return versioned_error(ErrorCode.DATA_UNAVAILABLE, 503)
    except ProtocolError as error:
        logging.getLogger(__name__).error("Preview registry envelope rejected: %s", error.code.value)
        return versioned_error(ErrorCode.DATA_UNAVAILABLE, 503)


@app.get(EVENTS_PATH)
async def events_page(request: Request):
    role = access.role(request)
    if role not in (Role.INSPECTOR, Role.DEVELOPER):
        return versioned_error(ErrorCode.FORBIDDEN, 403)
    try:
        if set(request.query_params) - {"before"} or len(request.query_params.getlist("before")) > 1:
            raise ValueError("invalid query")
        cursor = parse_cursor(request.query_params.get("before"))
    except ValueError:
        return versioned_error(ErrorCode.INVALID_REQUEST, 400)
    try:
        return JSONResponse(await logger_gateway.page(cursor, role == Role.DEVELOPER))
    except LoggerUnavailable:
        return versioned_error(ErrorCode.DATA_UNAVAILABLE, 503)


@app.get("/api/v1/development/data/registry")
def development_data_registry(request: Request):
    role = access.role(request)
    if access.origin and role is None:
        return access.response("AUTH_REQUIRED", 401)
    try:
        return JSONResponse(registry_view(get_data_gateway().registry_payload(), role))
    except DataUnavailable:
        return JSONResponse({"error": {"code": "DATA_UNAVAILABLE"}}, status_code=503)


@app.get("/api/v1/development/data/snapshot/{group}")
def development_data_snapshot(group: str, request: Request):
    role = access.role(request)
    if access.origin and role is None:
        return access.response("AUTH_REQUIRED", 401)
    if role == Role.OBSERVER and not observer_rest_allowed("GET",request.url.path):
        return access.response("FORBIDDEN", 403)
    try:
        return JSONResponse(snapshot_view(get_data_gateway().snapshot(group), role))
    except UnknownGroup:
        return JSONResponse({"error": {"code": "UNKNOWN_DATA_GROUP"}}, status_code=404)
    except DataUnavailable:
        return JSONResponse({"error": {"code": "DATA_UNAVAILABLE"}}, status_code=503)

@app.post(PROGRAM_MODE_PATH)
async def select_program_mode(request: Request):
    # The Control pair must already be synchronized. No Web-local grant or
    # authority fallback; SCH rechecks the exact session, generation and lease.
    session = access.session(request)
    if (session is None or session.role not in (Role.INSPECTOR, Role.DEVELOPER)
            or not access.post_allowed(request) or not control_connections.ready(session)):
        return access.response("FORBIDDEN", 403)
    body = await json_object(request)
    try:
        if (body is None or set(body) != {"mode", "revision", "logic_instance", "generation", "lease_id"}
                or body["mode"] not in ("MAN", "AUTO") or type(body["revision"]) is not int
                or not 1 <= body["revision"] <= 9007199254740991):
            raise ValueError("invalid mode request")
        generation, lease, instance = (canonical(body[k]) for k in ("generation", "lease_id", "logic_instance"))
    except (ValueError, TypeError):
        return access.response("INVALID_REQUEST", 400)
    if not access._session_is_current(session) or not control_connections.ready(session):
        return access.response("FORBIDDEN", 403)
    native = access.native
    result = "UNAVAILABLE" if native is None else await native.select_mode(
        session, generation, lease, body["mode"], body["revision"], instance)
    code = {"ADMITTED":202,"AUTHORITY_DENIED":403,"BUSY":409,"REJECTED":409,
            "UNAVAILABLE":503,"UNCONFIRMED":503}[result]
    return JSONResponse({"state":result,"hardware_dispatch":False},status_code=code)

@app.get(CAPTURE_STATUS_PREFIX + "/{request_id}")
async def capture_status(request_id: str, request: Request):
    session = access.session(request)
    if not access.origin or session is None or session.role not in (Role.INSPECTOR, Role.DEVELOPER):
        return versioned_error(ErrorCode.FORBIDDEN, 403)
    if sch_request_id(request_id):
        if access.native is None:
            return versioned_error(ErrorCode.FORBIDDEN,403)
        result=await access.native.capture_status(request_id)
        if access.session(request) is not session:
            return versioned_error(ErrorCode.AUTH_REQUIRED,401)
        code=404 if result["state"]=="NOT_FOUND" else 503 if result["state"]=="OUTCOME_UNKNOWN" else 200
        return JSONResponse(result,status_code=code)
    if not uuid4_id(request_id):
        return versioned_error(ErrorCode.INVALID_REQUEST, 400)
    result = await capture_gateway.query(request_id)
    if access.session(request) is not session:
        return versioned_error(ErrorCode.AUTH_REQUIRED, 401)
    code = (409 if result.state == "BUSY" else 404 if result.state == "NOT_FOUND" else
            503 if result.state == "OUTCOME_UNKNOWN" or result.error_code == "CAPTURE_UNAVAILABLE" else 200)
    return JSONResponse(result.public(), status_code=code)


@app.get(MEDIA_PREFIX + "/diagnostic")
async def diagnostic_media(request: Request, cursor: str = ""):
    return media_gateway.response(request, access, cursor, "diagnostic")


# Fixed actions only; no generic path or file-name lookup.
@app.get(MEDIA_PREFIX + "/{media_id}/metadata")
async def media_metadata(media_id: str, request: Request):
    return media_gateway.response(request, access, media_id, "metadata")


@app.get(MEDIA_PREFIX + "/{media_id}/original")
async def media_original(media_id: str, request: Request):
    return media_gateway.response(request, access, media_id, "original")


@app.get(MEDIA_PREFIX + "/{media_id}/thumbnail")
async def media_thumbnail(media_id: str, request: Request):
    return media_gateway.response(request, access, media_id, "thumbnail")


@app.get(MEDIA_PREFIX + "/{media_id}/playback")
async def media_playback(media_id: str, request: Request):
    return media_gateway.response(request, access, media_id, "playback")


if DIST.is_dir():
    app.mount("/", StaticFiles(directory=DIST, html=True), name="frontend")
else:
    @app.get("/")
    async def missing_build():
        return JSONResponse({"detail": "Build web/frontend first: npm run build"}, status_code=503)
