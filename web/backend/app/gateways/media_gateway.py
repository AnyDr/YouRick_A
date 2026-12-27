"""Authorized delivery from the existing MediaReader, not a second archive."""

from contextlib import ExitStack
from dataclasses import asdict
import logging
import os
from pathlib import Path
import re
from threading import Lock
from uuid import UUID

import anyio
from fastapi.responses import JSONResponse, Response

from app.protocol import ErrorCode, error_body
from app.sessions.permissions import media_record_allowed
from storage.reader import MediaReadError, MediaReader

LOG = logging.getLogger(__name__)
MEDIA_PREFIX = "/api/v1/media"
MAX_ACTIVE_READS = 2
CHUNK_BYTES = 256 * 1024
SEND_TIMEOUT_SECONDS = 10
_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY", "Cross-Origin-Resource-Policy": "same-origin"}
_RANGE = re.compile(r"bytes=([0-9]{0,20})-([0-9]{0,20})")


def media_error(code, status, headers=None):
    return JSONResponse(error_body(code), status_code=status, headers={**_HEADERS, **(headers or {})})


def _canonical_id(value):
    try:
        parsed = UUID(value)
        return parsed.version == 4 and str(parsed) == value
    except (ValueError, AttributeError, TypeError):
        return False


def byte_range(headers, size):
    """One bounded RFC byte range; ignore If-Range without a current validator."""
    values = headers.getlist("range")
    if not values or headers.getlist("if-range"):
        return 0, size - 1, False
    match = _RANGE.fullmatch(values[0]) if len(values) == 1 else None
    if match is None or size <= 0:
        raise ValueError("unsatisfiable range")
    first, last = match.groups()
    if not first:
        if not last or int(last) == 0:
            raise ValueError("unsatisfiable suffix")
        return max(0, size - int(last)), size - 1, True
    start, end = int(first), min(int(last), size - 1) if last else size - 1
    if not 0 <= start <= end:
        raise ValueError("unsatisfiable range")
    return start, end, True


def _reader_error(error):
    if error.code == "INVALID_MEDIA_ID":
        return media_error(ErrorCode.INVALID_REQUEST, 400)
    if error.code in ("NOT_FOUND", "NOT_COMMITTED", "MEDIA_MISSING"):
        return media_error(ErrorCode.DATA_UNAVAILABLE, 404)
    return media_error(ErrorCode.DATA_UNAVAILABLE, 503)


class MediaTransferAborted(RuntimeError):
    """After headers, abort rather than claim a successful incomplete transfer."""


class MediaGateway:
    def __init__(self, root=None, *, media_socket=None, media_access=None):
        # VISION-DEBT-02: explicit local Preview configuration only. No
        # auto-discovery of bench roots; replace with shared Storage config
        # at deployment integration, preserving MediaReader's root pin.
        self._root = Path(root) if root else None
        self._reader = None
        self._reader_lock = Lock()
        self._active = 0
        self._media_socket, self._media_access = media_socket, media_access

    def _get_reader(self):
        with self._reader_lock:
            if self._reader is None:
                if self._root is None or not self._root.is_absolute():
                    raise MediaReadError("CATALOGUE_UNAVAILABLE")
                self._reader = MediaReader(self._root)
            return self._reader

    def response(self, request, access, media_id, action):
        return _MediaResponse(self, request, access, media_id, action)

    async def deliver(self, request, access, session, media_id, action, scope, receive, send):
        # All admission and session checks run on the existing Web event loop.
        def current():
            return session is not None and access.session(request) is session

        async def bounded_send(message):
            with anyio.fail_after(SEND_TIMEOUT_SECONDS):
                await send(message)

        async def reject(code, status, headers=None):
            await media_error(code, status, headers)(scope, receive, bounded_send)

        if not current():
            await reject(ErrorCode.AUTH_REQUIRED, 401)
            return
        if not access.origin or not access.allows_transport(request):
            await reject(ErrorCode.FORBIDDEN, 403)
            return
        # Observer cannot probe catalogue existence until authoritative Mission
        # scoping exists. Do not query disk before the existing role gate.
        if not media_record_allowed(session.role, "playback" if action=="diagnostic" else action):
            await reject(ErrorCode.FORBIDDEN, 403)
            return
        if action=="diagnostic":
            from storage.media_delivery import _list_cursor
            try:
                _list_cursor(media_id)
            except (ValueError,TypeError):
                await reject(ErrorCode.INVALID_REQUEST,400)
                return
        elif not _canonical_id(media_id):
            await reject(ErrorCode.INVALID_REQUEST, 400)
            return
        if self._active >= MAX_ACTIVE_READS:
            await reject(ErrorCode.RATE_LIMITED, 429, {"Retry-After": "1"})
            return
        self._active += 1
        stack = ExitStack()
        started = False
        try:
            if action=="diagnostic":
                if self._media_socket is None or self._media_access is None:
                    await reject(ErrorCode.DATA_UNAVAILABLE,503)
                    return
                from storage.media_delivery import list_diagnostic
                try:
                    page=await anyio.to_thread.run_sync(list_diagnostic,self._media_socket,self._media_access,media_id)
                except (OSError,ValueError,RuntimeError,KeyError,TypeError):
                    await reject(ErrorCode.DATA_UNAVAILABLE,503)
                    return
                if not current():
                    await reject(ErrorCode.AUTH_REQUIRED,401)
                    return
                async def authorized_page_send(message):
                    if not current() or not media_record_allowed(session.role,"playback"):
                        raise MediaTransferAborted("media authority revoked")
                    await bounded_send(message)
                await JSONResponse(page,headers=_HEADERS)(scope,receive,authorized_page_send)
                return
            if self._media_socket is not None:
                # The only LIVE media delivery in R04 is a read-only diagnostic
                # JPEG derived from the exact committed original Media ID.
                if action != "playback" or self._media_access is None:
                    await reject(ErrorCode.DATA_UNAVAILABLE,404)
                    return
                from storage.media_delivery import open_view
                try:
                    fd,view = await anyio.to_thread.run_sync(
                        lambda: stack.enter_context(open_view(self._media_socket,self._media_access,media_id)))
                except (OSError,ValueError,RuntimeError,KeyError,TypeError):
                    await reject(ErrorCode.DATA_UNAVAILABLE,503)
                    return
                if not current():
                    await reject(ErrorCode.AUTH_REQUIRED,401)
                    return
                size=view["bytes"]
                headers={**_HEADERS,"Content-Type":"image/jpeg","Content-Length":str(size),
                         "X-Original-Media-ID":media_id,"X-Original-SHA256":view["source_sha256"],
                         "X-Diagnostic-Recipe":view["recipe"],"X-View-SHA256":view["sha256"]}
                for position in range(0,size,CHUNK_BYTES):
                    if not current() or not media_record_allowed(session.role,action):
                        if started: raise MediaTransferAborted("media authority revoked")
                        await reject(ErrorCode.AUTH_REQUIRED,401)
                        return
                    count=min(CHUNK_BYTES,size-position)
                    data=await anyio.to_thread.run_sync(os.pread,fd,count,position)
                    if len(data)!=count: raise MediaTransferAborted("short diagnostic JPEG")
                    if not current(): raise MediaTransferAborted("media authority revoked")
                    if not started:
                        await bounded_send({"type":"http.response.start","status":200,
                            "headers":[(k.lower().encode("ascii"),v.encode("ascii")) for k,v in headers.items()]})
                        started=True
                        if not current(): raise MediaTransferAborted("media authority revoked")
                    await bounded_send({"type":"http.response.body","body":data,"more_body":position+count<size})
                return
            reader = await anyio.to_thread.run_sync(self._get_reader)
            record = await anyio.to_thread.run_sync(reader.get_media, media_id)
            if not current():
                await reject(ErrorCode.AUTH_REQUIRED, 401)
                return
            if not media_record_allowed(session.role, action, record):
                await reject(ErrorCode.FORBIDDEN, 403)
                return
            if action == "metadata":
                # Explicit schema, no relative path, stored hashes/availability
                # are historical evidence. Keep integer timestamps as decimal
                # strings to avoid JS's loss of nanosecond precision.
                body = asdict(record)
                body["committed_ns"] = str(record.committed_ns)
                body["availability_checked_ns"] = (None if record.availability_checked_ns is None
                                                    else str(record.availability_checked_ns))
                response = await anyio.to_thread.run_sync(
                    lambda: JSONResponse({"version": "1.0", "media": body}, headers=_HEADERS))
                if not current():
                    await reject(ErrorCode.AUTH_REQUIRED, 401)
                    return
                # Send in one body, not the generic 512 KiB state envelope.
                async def authorized_send(message):
                    if not current() or not media_record_allowed(session.role, action, record):
                        raise MediaTransferAborted("media authority revoked")
                    await bounded_send(message)
                await response(scope, receive, authorized_send)
                return
            if action != "original" or record.kind == "CACHE":
                # VISION-DEBT-03: no authoritative derivative/recording link
                # exists yet; never substitute an unrelated cached file.
                await reject(ErrorCode.DATA_UNAVAILABLE, 404)
                return

            opened = await anyio.to_thread.run_sync(
                lambda: stack.enter_context(reader.open_media(media_id)))
            record = opened.record
            if not current():
                await reject(ErrorCode.AUTH_REQUIRED, 401)
                return
            if not media_record_allowed(session.role, action, record) or record.kind == "CACHE":
                await reject(ErrorCode.FORBIDDEN, 403)
                return
            try:
                first, last, partial = byte_range(request.headers, record.expected_bytes)
            except ValueError:
                await reject(ErrorCode.INVALID_REQUEST, 416,
                             {"Content-Range": f"bytes */{record.expected_bytes}", "Accept-Ranges": "bytes"})
                return
            headers = {**_HEADERS, "Content-Type": "application/octet-stream",
                       "Content-Disposition": f'attachment; filename="{record.media_id}.{record.extension}"',
                       "Content-Length": str(last - first + 1), "Accept-Ranges": "bytes"}
            if partial:
                headers["Content-Range"] = f"bytes {first}-{last}/{record.expected_bytes}"
            # Read the first block before sending headers, so a failed open/read
            # can still produce a normal versioned error.
            position = first
            while position <= last:
                if not current() or not media_record_allowed(session.role, action, record):
                    if started:
                        raise MediaTransferAborted("media authority revoked")
                    await reject(ErrorCode.AUTH_REQUIRED, 401)
                    return
                data = await anyio.to_thread.run_sync(opened.read_at, position,
                                                       min(CHUNK_BYTES, last - position + 1))
                if not current() or not media_record_allowed(session.role, action, record):
                    if started:
                        raise MediaTransferAborted("media authority revoked")
                    await reject(ErrorCode.AUTH_REQUIRED, 401)
                    return
                if not started:
                    await bounded_send({"type": "http.response.start", "status": 206 if partial else 200,
                                        "headers": [(k.lower().encode("ascii"), v.encode("ascii"))
                                                    for k, v in headers.items()]})
                    started = True
                    # Sending headers may have awaited backpressure.
                    if not current() or not media_record_allowed(session.role, action, record):
                        raise MediaTransferAborted("media authority revoked")
                position += len(data)
                await bounded_send({"type": "http.response.body", "body": data,
                                    "more_body": position <= last})
        except MediaReadError as error:
            if started:
                LOG.warning("Media transfer interrupted: %s", error.code)
                raise MediaTransferAborted("media read interrupted") from None
            if not current():
                await reject(ErrorCode.AUTH_REQUIRED, 401)
            else:
                await _reader_error(error)(scope, receive, bounded_send)
        finally:
            # run_sync does not abandon a running worker on cancellation.
            # Close pinned file/root descriptors before admitting another read.
            try:
                with anyio.CancelScope(shield=True):
                    await anyio.to_thread.run_sync(stack.close)
            finally:
                self._active -= 1


class _MediaResponse(Response):
    """Owns the full ASGI lifetime, including disconnect before body start."""

    def __init__(self, gateway, request, access, media_id, action):
        super().__init__()
        self.gateway, self.request, self.access = gateway, request, access
        self.session = access.session(request)
        self.media_id, self.action = media_id, action

    async def __call__(self, scope, receive, send):
        async with anyio.create_task_group() as group:
            async def watch_disconnect():
                while True:
                    if (await receive())["type"] == "http.disconnect":
                        group.cancel_scope.cancel()
                        return
            group.start_soon(watch_disconnect)
            try:
                await self.gateway.deliver(self.request, self.access, self.session,
                                           self.media_id, self.action, scope, receive, send)
            finally:
                group.cancel_scope.cancel()
