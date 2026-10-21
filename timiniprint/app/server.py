"""Local print server: keeps the printer link open between jobs and takes jobs over HTTP.

The server only listens on 127.0.0.1 and rejects browser requests (Origin header,
unexpected Host header), so only local tools such as the CLI, curl or Shortcuts can
use it. Uploaded files are printed from their content; the server never reads a
path given by a client.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import http.client
import json
import os
import signal
import tempfile
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit

from ..protocol.responses import DEV_STATE_CMD, PrinterMessage, count_commands
from ..transport.bluetooth import DeviceInfo, SppBackend
from ..transport.flow import END_OF_JOB_TIMEOUT_S
from ..transport.serial import SerialTransport
from .config import DEFAULT_IDLE_TIMEOUT_S, DEFAULT_SERVER_PORT, coerce_option

SERVER_HOST = "127.0.0.1"
SERVICE_NAME = "timiniprint"
MAX_BODY_BYTES = 32 * 1024 * 1024
JOB_TIMEOUT_S = 300.0
STATUS_TIMEOUT_S = 0.5

SUFFIX_CONTENT_TYPES = {
    ".txt": "text/plain; charset=utf-8",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
}
CONTENT_TYPE_SUFFIXES = {
    "text/plain": ".txt",
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/bmp": ".bmp",
}
ACTIONS = ("print", "feed", "retract")


class JobError(ValueError):
    """The job cannot be rendered (bad file or option); the printer link is not involved."""


@dataclass(frozen=True)
class PrintRequest:
    action: str = "print"
    suffix: str = ".txt"
    data: bytes = b""
    options: Dict[str, Any] = field(default_factory=dict)


class PrinterLink:
    """A printer connection kept open by the print service."""

    description = "printer"

    async def connect(self) -> None:
        raise NotImplementedError

    async def disconnect(self) -> None:
        raise NotImplementedError

    def is_connected(self) -> bool:
        raise NotImplementedError

    async def write(self, data: bytes) -> None:
        raise NotImplementedError

    async def wait_for_messages(self, cmd: int, count: int, timeout: float) -> List[PrinterMessage]:
        """Printer messages with this command since the last write; none if the link cannot tell."""
        return []


class SerialLink(PrinterLink):
    def __init__(self, transport: SerialTransport, chunk_size: int, interval_ms: int, description: str) -> None:
        self._transport = transport
        self._chunk_size = chunk_size
        self._interval_ms = interval_ms
        self.description = description

    async def connect(self) -> None:
        await self._transport.connect()

    async def disconnect(self) -> None:
        await self._transport.disconnect()

    def is_connected(self) -> bool:
        return self._transport.is_connected()

    async def write(self, data: bytes) -> None:
        await self._transport.write(data, self._chunk_size, self._interval_ms)


class BluetoothLink(PrinterLink):
    def __init__(
        self,
        backend: SppBackend,
        resolve_device: Callable[[], Awaitable[DeviceInfo]],
        chunk_size: int,
        interval_ms: int,
        description: str,
    ) -> None:
        self._backend = backend
        self._resolve_device = resolve_device
        self._device: Optional[DeviceInfo] = None
        self._chunk_size = chunk_size
        self._interval_ms = interval_ms
        self.description = description

    async def connect(self) -> None:
        # Resolve once: reconnecting to a known address skips the scan.
        if self._device is None:
            self._device = await self._resolve_device()
        await self._backend.connect(self._device, pairing_hint=self._device.paired is False)

    async def disconnect(self) -> None:
        await self._backend.disconnect()

    def is_connected(self) -> bool:
        return self._backend.is_connected()

    async def write(self, data: bytes) -> None:
        await self._backend.write(data, self._chunk_size, self._interval_ms)

    async def wait_for_messages(self, cmd: int, count: int, timeout: float) -> List[PrinterMessage]:
        return await self._backend.wait_for_messages(cmd, count, timeout)


class PrintService:
    """Runs jobs one at a time on a printer link that stays open between jobs.

    Jobs run on a private event loop thread; HTTP handler threads submit them and
    wait for the result. The link is closed after idle_timeout_s without jobs
    (0 keeps it open) and reopened by the next job.
    """

    def __init__(
        self,
        link: PrinterLink,
        render: Callable[[PrintRequest, Optional[str]], Iterable[bytes]],
        idle_timeout_s: float = DEFAULT_IDLE_TIMEOUT_S,
        log: Callable[[str], None] = lambda message: None,
        identity: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._link = link
        self._render = render
        self._idle_timeout_s = idle_timeout_s
        self._log = log
        self.identity = dict(identity or {})
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="timiniprint-service", daemon=True)
        self._lock: Optional[asyncio.Lock] = None
        self._watchdog: Optional[asyncio.Future] = None
        self._last_activity = time.monotonic()
        self._wait_for_end = True
        self.jobs_done = 0
        self.last_error: Optional[str] = None

    @property
    def link_description(self) -> str:
        return self._link.description

    def start(self) -> None:
        self._thread.start()
        # Not awaited: the server answers while the first connection is attempted.
        asyncio.run_coroutine_threadsafe(self._start(), self._loop)

    def stop(self) -> None:
        try:
            asyncio.run_coroutine_threadsafe(self._stop(), self._loop).result(10)
        finally:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(5)

    def submit(self, request: PrintRequest, timeout: float = JOB_TIMEOUT_S) -> Dict[str, Any]:
        return asyncio.run_coroutine_threadsafe(self._run_job(request), self._loop).result(timeout)

    def status(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "service": SERVICE_NAME,
            **self.identity,
            "link": self._link.description,
            "connected": self._link.is_connected(),
            "jobs_done": self.jobs_done,
            "last_error": self.last_error,
        }

    async def _start(self) -> None:
        # Created before the first await, so jobs queued behind _start() find the lock.
        self._lock = asyncio.Lock()
        if self._idle_timeout_s > 0:
            self._watchdog = asyncio.ensure_future(self._close_when_idle())
        async with self._lock:
            try:
                await self._link.connect()
                self._log(f"connected to {self._link.description}")
            except Exception as exc:
                self.last_error = str(exc)
                self._log(f"printer not reachable yet ({exc}); the next job will retry")
            self._last_activity = time.monotonic()

    async def _stop(self) -> None:
        if self._watchdog is not None:
            self._watchdog.cancel()
        await self._safe_disconnect()

    async def _run_job(self, request: PrintRequest) -> Dict[str, Any]:
        assert self._lock is not None
        async with self._lock:
            started = time.monotonic()
            payload = await self._loop.run_in_executor(None, self._render_payload, request)
            try:
                await self._send(payload)
            except Exception as exc:
                self.last_error = str(exc)
                self._last_activity = time.monotonic()
                raise
            elapsed = time.monotonic() - started
            printed = await self._wait_until_printed(payload, started)
            self._last_activity = time.monotonic()
            self.jobs_done += 1
            self.last_error = None
            label = request.suffix if request.action == "print" else request.action
            result = {"ok": True, "bytes": len(payload), "seconds": round(elapsed, 3)}
            summary = f"{label}: {len(payload)} bytes sent in {elapsed:.2f}s"
            if printed is not None:
                result["printed_seconds"] = round(printed, 3)
                summary += f", printer done after {printed:.2f}s"
            self._log(summary)
            return result

    async def _wait_until_printed(self, payload: bytes, started: float) -> Optional[float]:
        """Seconds from the job start until the printer answered the end-of-job state query."""
        expected = count_commands(payload, DEV_STATE_CMD)
        if not expected or not self._wait_for_end:
            return None
        try:
            replies = await self._link.wait_for_messages(DEV_STATE_CMD, expected, END_OF_JOB_TIMEOUT_S)
        except Exception as exc:
            self._log(f"could not wait for the end of the job: {exc}")
            return None
        if len(replies) < expected:
            # Printers or links that never answer would otherwise delay every job.
            self._wait_for_end = False
            self._log("the printer does not report the end of jobs; not waiting for it anymore")
            return None
        return replies[-1].received_at - started

    def _render_payload(self, request: PrintRequest) -> bytes:
        path = None
        try:
            if request.action == "print":
                with tempfile.NamedTemporaryFile(suffix=request.suffix, delete=False) as handle:
                    handle.write(request.data)
                    path = handle.name
            return b"".join(self._render(request, path))
        except Exception as exc:
            raise JobError(str(exc)) from exc
        finally:
            if path and os.path.exists(path):
                os.remove(path)

    async def _send(self, payload: bytes) -> None:
        reused = self._link.is_connected()
        if not reused:
            await self._link.connect()
        try:
            await self._link.write(payload)
            return
        except Exception as exc:
            await self._safe_disconnect()
            if not reused:
                raise
            # A link kept open since the previous job may be stale (printer switched
            # off and on): reconnect and send once more.
            self._log(f"printer link lost ({exc}), reconnecting")
        await self._link.connect()
        try:
            await self._link.write(payload)
        except Exception:
            await self._safe_disconnect()
            raise

    async def _close_when_idle(self) -> None:
        assert self._lock is not None
        while True:
            await asyncio.sleep(min(5.0, self._idle_timeout_s))
            idle = time.monotonic() - self._last_activity
            if idle < self._idle_timeout_s or self._lock.locked() or not self._link.is_connected():
                continue
            async with self._lock:
                self._log(f"idle for {idle:.0f}s, closing {self._link.description}")
                await self._safe_disconnect()

    async def _safe_disconnect(self) -> None:
        try:
            await self._link.disconnect()
        except Exception as exc:
            self._log(f"disconnect failed: {exc}")


class _HttpError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class _RequestHandler(BaseHTTPRequestHandler):
    server_version = "TiMiniPrint"
    service: PrintService

    def do_GET(self) -> None:
        if not self._check_caller():
            return
        if urlsplit(self.path).path != "/status":
            self._reply(404, {"ok": False, "error": "Not found"})
            return
        self._reply(200, self.service.status())

    def do_POST(self) -> None:
        if not self._check_caller():
            return
        url = urlsplit(self.path)
        action = url.path.strip("/")
        if action not in ACTIONS:
            self._reply(404, {"ok": False, "error": "Not found"})
            return
        try:
            request = self._read_request(action, url.query)
        except _HttpError as exc:
            self._reply(exc.status, {"ok": False, "error": str(exc)})
            return
        try:
            result = self.service.submit(request)
        except JobError as exc:
            self._reply(422, {"ok": False, "error": str(exc)})
        except concurrent.futures.TimeoutError:
            self._reply(504, {"ok": False, "error": "The printer did not finish in time"})
        except Exception as exc:
            self._reply(502, {"ok": False, "error": str(exc)})
        else:
            self._reply(200, result)

    def log_message(self, format: str, *args: Any) -> None:
        # Jobs are logged by the service; skip the per-request access log.
        return

    def _check_caller(self) -> bool:
        # Web pages send an Origin header (and DNS rebinding shows up in Host):
        # only local tools may drive the printer.
        if self.headers.get("Origin"):
            self._reply(403, {"ok": False, "error": "Requests from web pages are not allowed"})
            return False
        port = self.server.server_address[1]
        host = (self.headers.get("Host") or "").strip().lower()
        if host not in {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}:
            self._reply(403, {"ok": False, "error": "Unexpected Host header"})
            return False
        return True

    def _read_request(self, action: str, query: str) -> PrintRequest:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise _HttpError(400, "Invalid Content-Length") from None
        if length > MAX_BODY_BYTES:
            raise _HttpError(413, f"Body larger than {MAX_BODY_BYTES} bytes")
        data = self.rfile.read(length) if length > 0 else b""
        if action != "print":
            return PrintRequest(action=action)
        options: Dict[str, Any] = {}
        filename = None
        for key, value in parse_qsl(query, keep_blank_values=True):
            if key == "filename":
                filename = value
                continue
            try:
                options[key] = coerce_option(key, value)
            except ValueError as exc:
                raise _HttpError(400, str(exc)) from None
        if not data:
            raise _HttpError(400, "Nothing to print: the request body is empty")
        return PrintRequest(action, self._suffix(filename), data, options)

    def _suffix(self, filename: Optional[str]) -> str:
        if filename:
            suffix = os.path.splitext(filename)[1].lower()
            if suffix not in SUFFIX_CONTENT_TYPES:
                raise _HttpError(415, f"Unsupported file type: {filename}")
            return suffix
        content_type = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        suffix = CONTENT_TYPE_SUFFIXES.get(content_type)
        if suffix is None:
            supported = ", ".join(sorted(CONTENT_TYPE_SUFFIXES))
            raise _HttpError(415, f"Unsupported Content-Type '{content_type}'. Use {supported} or ?filename=NAME")
        return suffix

    def _reply(self, status: int, payload: Dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def make_server(service: PrintService, port: int = DEFAULT_SERVER_PORT) -> ThreadingHTTPServer:
    handler = type("PrintRequestHandler", (_RequestHandler,), {"service": service})
    return ThreadingHTTPServer((SERVER_HOST, port), handler)


def run_server(service: PrintService, port: int, log: Callable[[str], None]) -> int:
    try:
        server = make_server(service, port)
    except OSError as exc:
        raise RuntimeError(f"Cannot listen on {SERVER_HOST}:{port} ({exc}); is a print server already running?") from exc
    service.start()
    log(f"listening on http://{SERVER_HOST}:{server.server_address[1]} for {service.link_description}")
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log("stopping")
    finally:
        server.server_close()
        service.stop()
    return 0


class PrintServerClient:
    def __init__(self, port: int = DEFAULT_SERVER_PORT) -> None:
        self._port = port

    def status(self) -> Optional[Dict[str, Any]]:
        """Return the server status, or None when no print server answers."""
        try:
            status, payload = self._request("GET", "/status", timeout=STATUS_TIMEOUT_S)
        except (OSError, http.client.HTTPException, ValueError):
            return None
        if status != 200 or payload.get("service") != SERVICE_NAME:
            return None
        return payload

    def submit(self, request: PrintRequest) -> Dict[str, Any]:
        path = "/" + request.action
        headers: Dict[str, str] = {}
        if request.action == "print":
            headers["Content-Type"] = SUFFIX_CONTENT_TYPES[request.suffix]
            if request.options:
                path += "?" + urlencode({key: _query_value(value) for key, value in request.options.items()})
        status, payload = self._request("POST", path, body=request.data, headers=headers, timeout=JOB_TIMEOUT_S + 10)
        if status != 200:
            raise RuntimeError(f"Print server error: {payload.get('error') or status}")
        return payload

    def _request(
        self,
        method: str,
        path: str,
        body: Optional[bytes] = None,
        headers: Optional[Dict[str, str]] = None,
        timeout: float = STATUS_TIMEOUT_S,
    ) -> Tuple[int, Dict[str, Any]]:
        connection = http.client.HTTPConnection(SERVER_HOST, self._port, timeout=timeout)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            raw = response.read()
        finally:
            connection.close()
        return response.status, json.loads(raw.decode("utf-8")) if raw else {}


def _query_value(value: Any) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)
