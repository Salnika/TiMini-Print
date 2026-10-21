from __future__ import annotations

import asyncio
import http.client
import json
import threading
import time
import unittest
from typing import Dict, List, Optional, Tuple

from timiniprint.app.server import (
    PrinterLink,
    PrintRequest,
    PrintServerClient,
    PrintService,
    make_server,
)
from timiniprint.protocol.commands import blackening_cmd, dev_state_cmd
from timiniprint.protocol.responses import PrinterMessage


class _FakeLink(PrinterLink):
    description = "fake printer"

    def __init__(self, fail_writes: int = 0, fail_connects: int = 0, write_delay: float = 0.0) -> None:
        self.connected = False
        self.events: List[str] = []
        self.payloads: List[bytes] = []
        self.max_concurrent_writes = 0
        self._active_writes = 0
        self._fail_writes = fail_writes
        self._fail_connects = fail_connects
        self._write_delay = write_delay

    async def connect(self) -> None:
        if self._fail_connects:
            self._fail_connects -= 1
            self.events.append("connect-failed")
            raise RuntimeError("printer is off")
        self.connected = True
        self.events.append("connect")

    async def disconnect(self) -> None:
        self.connected = False
        self.events.append("disconnect")

    def is_connected(self) -> bool:
        return self.connected

    async def write(self, data: bytes) -> None:
        self._active_writes += 1
        self.max_concurrent_writes = max(self.max_concurrent_writes, self._active_writes)
        try:
            await asyncio.sleep(self._write_delay)
            if self._fail_writes:
                self._fail_writes -= 1
                self.events.append("write-failed")
                raise RuntimeError("link lost")
            self.payloads.append(data)
            self.events.append("write")
        finally:
            self._active_writes -= 1


class _ReportingLink(_FakeLink):
    """Answers (or not) the end-of-job state query."""

    def __init__(self, answers: bool) -> None:
        super().__init__()
        self._answers = answers
        self.waits = 0

    async def wait_for_messages(self, cmd: int, count: int, timeout: float) -> List[PrinterMessage]:
        self.waits += 1
        if not self._answers:
            return []
        return [PrinterMessage(cmd, b"\x00", received_at=time.monotonic()) for _ in range(count)]


def _render_job(request: PrintRequest, path: Optional[str]) -> List[bytes]:
    return [blackening_cmd(3, False), dev_state_cmd(False)]


def _render(request: PrintRequest, path: Optional[str]) -> List[bytes]:
    if request.action != "print":
        return [request.action.encode()]
    with open(path, "rb") as handle:
        data = handle.read()
    if data == b"boom":
        raise ValueError("cannot render")
    options = ",".join(f"{key}={value}" for key, value in sorted(request.options.items()))
    return [request.suffix.encode(), b":", data, b"|", options.encode()]


class PrintServerTests(unittest.TestCase):
    def _start(self, link: _FakeLink, idle_timeout_s: float = 0, render=_render) -> PrintServerClient:
        service = PrintService(
            link,
            render,
            idle_timeout_s=idle_timeout_s,
            identity={"model": "X6h", "serial": "/dev/cu.test", "bluetooth": None},
        )
        server = make_server(service, port=0)
        service.start()
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(service.stop)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.port = server.server_address[1]
        return PrintServerClient(self.port)

    def _raw(
        self,
        method: str,
        path: str,
        body: bytes = b"",
        headers: Optional[Dict[str, str]] = None,
    ) -> Tuple[int, Dict[str, object]]:
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            connection.close()

    def test_jobs_reuse_the_link_opened_at_startup(self) -> None:
        link = _FakeLink()
        client = self._start(link)

        first = client.submit(PrintRequest("print", ".txt", b"hello", {"darkness": 4, "text_hard_wrap": True}))
        client.submit(PrintRequest("print", ".pdf", b"%PDF"))
        client.submit(PrintRequest(action="feed"))

        self.assertEqual(first["bytes"], len(b".txt:hello|darkness=4,text_hard_wrap=True"))
        self.assertEqual(
            link.payloads,
            [b".txt:hello|darkness=4,text_hard_wrap=True", b".pdf:%PDF|", b"feed"],
        )
        self.assertEqual(link.events, ["connect", "write", "write", "write"])

    def test_status_identifies_the_printer(self) -> None:
        client = self._start(_FakeLink())
        client.submit(PrintRequest(action="feed"))

        status = client.status()

        self.assertEqual(status["service"], "timiniprint")
        self.assertEqual(status["model"], "X6h")
        self.assertEqual(status["serial"], "/dev/cu.test")
        self.assertTrue(status["connected"])
        self.assertEqual(status["jobs_done"], 1)

    def test_status_is_none_without_server(self) -> None:
        self._start(_FakeLink())
        unused_port = self.port
        self.doCleanups()

        self.assertIsNone(PrintServerClient(unused_port).status())

    def test_reconnects_once_when_the_kept_link_is_stale(self) -> None:
        link = _FakeLink(fail_writes=1)
        client = self._start(link)
        time.sleep(0.05)

        client.submit(PrintRequest("print", ".txt", b"ticket"))

        self.assertEqual(link.events, ["connect", "write-failed", "disconnect", "connect", "write"])
        self.assertEqual(link.payloads, [b".txt:ticket|"])

    def test_reports_printer_errors(self) -> None:
        link = _FakeLink(fail_connects=2)
        client = self._start(link)

        with self.assertRaises(RuntimeError) as error:
            client.submit(PrintRequest("print", ".txt", b"ticket"))

        self.assertIn("printer is off", str(error.exception))
        self.assertEqual(client.status()["last_error"], "printer is off")

    def test_render_errors_leave_the_link_alone(self) -> None:
        link = _FakeLink()
        client = self._start(link)
        time.sleep(0.05)

        with self.assertRaises(RuntimeError) as error:
            client.submit(PrintRequest("print", ".txt", b"boom"))

        self.assertIn("cannot render", str(error.exception))
        self.assertEqual(link.events, ["connect"])

    def test_jobs_run_one_at_a_time(self) -> None:
        link = _FakeLink(write_delay=0.05)
        client = self._start(link)
        threads = [
            threading.Thread(target=client.submit, args=(PrintRequest("print", ".txt", f"job{index}".encode()),))
            for index in range(4)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)

        self.assertEqual(len(link.payloads), 4)
        self.assertEqual(link.max_concurrent_writes, 1)

    def test_idle_link_is_closed_and_reopened(self) -> None:
        link = _FakeLink()
        client = self._start(link, idle_timeout_s=0.1)
        time.sleep(0.35)

        self.assertEqual(link.events, ["connect", "disconnect"])
        client.submit(PrintRequest("print", ".txt", b"later"))
        self.assertEqual(link.events, ["connect", "disconnect", "connect", "write"])

    def test_rejects_web_pages_and_bad_requests(self) -> None:
        self._start(_FakeLink())
        cases = [
            ("POST", "/print", b"hi", {"Content-Type": "text/plain", "Origin": "https://evil.example"}, 403),
            ("GET", "/status", b"", {"Host": "evil.example"}, 403),
            ("GET", "/nope", b"", {}, 404),
            ("POST", "/print", b"hi", {"Content-Type": "application/zip"}, 415),
            ("POST", "/print?filename=ticket.docx", b"hi", {}, 415),
            ("POST", "/print?darkness=9", b"hi", {"Content-Type": "text/plain"}, 400),
            ("POST", "/print?serial=/dev/x", b"hi", {"Content-Type": "text/plain"}, 400),
            ("POST", "/print", b"", {"Content-Type": "text/plain"}, 400),
        ]
        for method, path, body, headers, expected in cases:
            with self.subTest(method=method, path=path, headers=headers):
                status, payload = self._raw(method, path, body, headers)
                self.assertEqual(status, expected)
                self.assertFalse(payload["ok"])

    def test_reports_when_the_printer_reached_the_end_of_the_job(self) -> None:
        link = _ReportingLink(answers=True)
        client = self._start(link, render=_render_job)

        result = client.submit(PrintRequest("print", ".txt", b"ticket"))

        self.assertGreaterEqual(result["printed_seconds"], 0)
        self.assertEqual(link.waits, 1)

    def test_stops_waiting_when_the_printer_never_reports_the_end(self) -> None:
        link = _ReportingLink(answers=False)
        client = self._start(link, render=_render_job)

        first = client.submit(PrintRequest("print", ".txt", b"one"))
        second = client.submit(PrintRequest("print", ".txt", b"two"))

        self.assertNotIn("printed_seconds", first)
        self.assertNotIn("printed_seconds", second)
        self.assertEqual(link.waits, 1)

    def test_accepts_filename_instead_of_content_type(self) -> None:
        link = _FakeLink()
        self._start(link)

        status, payload = self._raw("POST", "/print?filename=ticket.PNG&darkness=2", b"img")

        self.assertEqual(status, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(link.payloads, [b".png:img|darkness=2"])


if __name__ == "__main__":
    unittest.main()
