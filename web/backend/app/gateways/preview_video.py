"""Private authorized CAM01 BENCH MJPEG; no acquisition or command authority."""

import time

import anyio
from fastapi import Request
from fastapi.responses import JSONResponse

from app.gateways.preview_gateway import MAX_AGE_NS
from app.protocol import ErrorCode, error_body
from app.sessions.preview import Role
from vision.provider import PREVIEW_MAX_BYTES, PREVIEW_SIZE

VIDEO_PATH = "/api/v1/development/preview/CAM01/mjpeg"
STATUS_PATH = "/api/v1/development/preview/CAM01/status"
BOUNDARY = "yorik-preview-frame"
MAX_STREAMS = 5
POLL_S = .025
SEND_TIMEOUT_S = .5
_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY", "Cross-Origin-Resource-Policy": "same-origin"}


class PreviewVideoMiddleware:
    """Fixed ASGI endpoint outside buffered HTTP middleware.

    This owns the actual ASGI send and its deadline, rather than a buffered
    StreamingResponse behind BaseHTTPMiddleware. All other paths pass through
    unchanged; the fixed path independently applies existing access policy.
    """

    def __init__(self, app, *, get_access, get_gateway):
        self.app, self.get_access, self.get_gateway = app, get_access, get_gateway
        self._active = set()  # server session IDs; only the Web event loop mutates

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] not in (VIDEO_PATH, STATUS_PATH):
            await self.app(scope, receive, send)
            return
        request = Request(scope, receive=receive)
        access = self.get_access()
        session = access.session(request)

        async def bounded_send(message, timeout=SEND_TIMEOUT_S):
            with anyio.fail_after(timeout):
                await send(message)

        async def reject(code, status):
            headers = dict(_HEADERS)
            if status == 429 or status == 503:
                headers["Retry-After"] = "1"
            await JSONResponse(error_body(code), status_code=status, headers=headers)(scope, receive, bounded_send)

        origins = request.headers.getlist("origin")
        fetch_sites = request.headers.getlist("sec-fetch-site")
        if (not access.origin or len(request.headers.getlist("host")) != 1
                or not access.allows_transport(request)
                or origins not in ([], [access.request_origin(request)])
                or fetch_sites not in ([], ["same-origin"], ["none"])
                or request.method != "GET"):
            await reject(ErrorCode.FORBIDDEN, 403)
            return
        if session is None:
            await reject(ErrorCode.AUTH_REQUIRED, 401)
            return
        if session.role not in (Role.INSPECTOR, Role.DEVELOPER, Role.OBSERVER):
            await reject(ErrorCode.FORBIDDEN, 403)
            return
        if scope.get("query_string") or request.headers.getlist("range"):
            await reject(ErrorCode.INVALID_REQUEST, 400)
            return
        if scope["path"] == STATUS_PATH:
            gateway = self.get_gateway()
            view = gateway.snapshot() if gateway.configured else None
            state = ("UNAVAILABLE" if view is None else
                     "STALE" if view.state == "STREAMING" and not self._frame(view) else view.state)
            if access.session(request) is not session:
                await reject(ErrorCode.AUTH_REQUIRED, 401)
                return
            await JSONResponse({"camera_id": "CAM01", "namespace": getattr(gateway, "namespace", "BENCH"), "state": state},
                               headers=_HEADERS)(scope, receive, bounded_send)
            return
        key = session.session_id
        if key in self._active or len(self._active) >= MAX_STREAMS:
            await reject(ErrorCode.RATE_LIMITED, 429)
            return
        gateway = self.get_gateway()
        if not gateway.configured or not self._frame(gateway.snapshot()):
            await reject(ErrorCode.DATA_UNAVAILABLE, 503)
            return
        # No await between checking the limits and claiming a slot.
        self._active.add(key)
        try:
            async with anyio.create_task_group() as group:
                async def watch_disconnect():
                    while True:
                        if (await receive())["type"] == "http.disconnect":
                            group.cancel_scope.cancel()
                            return
                group.start_soon(watch_disconnect)
                try:
                    await self._stream(request, access, session, gateway, bounded_send, reject)
                finally:
                    group.cancel_scope.cancel()
        finally:
            self._active.remove(key)

    @staticmethod
    def _frame(view):
        frame = view.frame
        if (view.state != "STREAMING" or frame is None or not view.worker_generation
                or (frame.metadata.width, frame.metadata.height) != PREVIEW_SIZE
                or not 0 < len(frame.jpeg) <= PREVIEW_MAX_BYTES):
            return None
        age = time.monotonic_ns() - frame.metadata.published_ns
        return frame if 0 <= age < MAX_AGE_NS else None

    async def _stream(self, request, access, session, gateway, send, reject):
        def current():
            return access.session(request) is session

        if not current():
            await reject(ErrorCode.AUTH_REQUIRED, 401)
            return
        view = gateway.snapshot()
        frame = self._frame(view)
        if frame is None:
            await reject(ErrorCode.DATA_UNAVAILABLE, 503)
            return
        epoch = view.worker_generation, frame.metadata.generation
        headers = {**_HEADERS, "Content-Type": f"multipart/x-mixed-replace; boundary={BOUNDARY}",
                   "X-Preview-Profile": getattr(gateway, "namespace", "BENCH") + "_CAM01_JPEG_640x360_10FPS"}
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(k.lower().encode("ascii"), v.encode("ascii")) for k, v in headers.items()]})
        sequence = 0
        while current():
            # Always re-read the single slot, including after a blocked send.
            # Never keep streaming across Worker/Preview generations or pause.
            view = gateway.snapshot()
            frame = self._frame(view)
            if frame is None or (view.worker_generation, frame.metadata.generation) != epoch:
                break
            m = frame.metadata
            if m.sequence < sequence:
                break
            if m.sequence == sequence:
                await anyio.sleep(POLL_S)
                continue
            # One complete bounded multipart part, no application-side queue.
            prefix = (f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\n"
                      f"Content-Length: {len(frame.jpeg)}\r\n"
                      f"X-Preview-Sequence: {m.sequence}\r\n"
                      f"X-Preview-Generation: {m.generation}\r\n"
                      f"X-Worker-Generation: {view.worker_generation}\r\n"
                      f"X-Preview-Published-Monotonic-Ns: {m.published_ns}\r\n"
                      f"X-Preview-Acquired-Monotonic-Ns: {m.acquired_ns}\r\n\r\n").encode("ascii")
            part = prefix + frame.jpeg + b"\r\n"
            remaining = (MAX_AGE_NS - (time.monotonic_ns() - m.published_ns)) / 1e9
            if remaining <= 0 or not current():
                break
            # Timeout aborts the HTTP response, freeing the slot. Already
            # handed-off network bytes cannot be recalled after revocation.
            await send({"type": "http.response.body", "body": part, "more_body": True},
                       min(SEND_TIMEOUT_S, remaining))
            sequence = m.sequence
            del part, frame, view
        # No stale JPEG on pause/loss/revocation. Clients must reconnect and
        # clear their rendered image when the stream ends (HUD integration).
        await send({"type": "http.response.body", "body": f"--{BOUNDARY}--\r\n".encode("ascii"),
                    "more_body": False})
