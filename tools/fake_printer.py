#!/usr/bin/env python3
"""Run the real CLI against an emulated serial printer on a pseudo-terminal.

The emulator pauses the transfer once with the printer flow-control message
(0xAE 0x10), resumes it later (0xAE 0x00), counts the bytes that still arrive
while paused, and checks that the received stream equals the expected jobs.
With --server, the jobs go through a print server (--serve) started on the same
pseudo-terminal. POSIX only (uses os.openpty). Your config file is ignored.
"""
from __future__ import annotations

import argparse
import os
import select
import socket
import sys
import tempfile
import threading
import time
from typing import List, Tuple

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from timiniprint.app import cli  # noqa: E402
from timiniprint.app.config import CONFIG_ENV_VAR  # noqa: E402
from timiniprint.app.server import PrintServerClient  # noqa: E402
from timiniprint.devices import PrinterModelRegistry  # noqa: E402

PAUSE = bytes.fromhex("51 78 ae 01 01 00 10 70 ff")
RESUME = bytes.fromhex("51 78 ae 01 01 00 00 00 ff")
MODEL = "X6h"
TEXT = "\n".join(f"Article {index:02d} .................. {index},50" for index in range(30))
PAUSE_AFTER_BYTES = 2000
PAUSE_SECONDS = 0.3


class FakePrinter(threading.Thread):
    def __init__(self, master_fd: int) -> None:
        super().__init__(daemon=True)
        self._fd = master_fd
        self.received = bytearray()
        self.bytes_while_paused = 0
        self.paused_at = 0.0
        self.resumed_at = 0.0
        self.stop = threading.Event()

    def run(self) -> None:
        while not self.stop.is_set():
            ready, _, _ = select.select([self._fd], [], [], 0.005)
            now = time.perf_counter()
            if self.paused_at and not self.resumed_at and now - self.paused_at >= PAUSE_SECONDS:
                os.write(self._fd, RESUME)
                self.resumed_at = now
            if not ready:
                continue
            data = os.read(self._fd, 4096)
            self.received += data
            if self.paused_at and not self.resumed_at:
                self.bytes_while_paused += len(data)
            if not self.paused_at and len(self.received) >= PAUSE_AFTER_BYTES:
                os.write(self._fd, PAUSE)
                self.paused_at = time.perf_counter()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", action="store_true", help="Send the jobs through a print server")
    parser.add_argument("--jobs", type=int, default=1, help="Number of receipts to print (default: 1)")
    return parser.parse_args()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def start_server(serial_path: str, port: int) -> None:
    serve_argv = [
        "--serve",
        "--serial",
        serial_path,
        "--model",
        MODEL,
        "--serial-open-delay-ms",
        "0",
        "--server-port",
        str(port),
        "--idle-timeout",
        "0",
    ]
    threading.Thread(target=cli.main, args=(serve_argv,), daemon=True).start()
    client = PrintServerClient(port)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        status = client.status()
        if status and status["connected"]:
            return
        time.sleep(0.02)
    raise RuntimeError("print server did not start")


def run_jobs(argv: List[str], jobs: int) -> List[Tuple[int, float]]:
    results = []
    for _ in range(jobs):
        start = time.perf_counter()
        exit_code = cli.main(argv)
        results.append((exit_code, time.perf_counter() - start))
    return results


def main() -> int:
    args = parse_args()
    # Ignore the user's config file: the expected bytes assume default options.
    os.environ[CONFIG_ENV_VAR] = os.path.join(tempfile.gettempdir(), f"timiniprint-fake-{os.getpid()}.json")
    master_fd, slave_fd = os.openpty()
    serial_path = os.ttyname(slave_fd)
    printer = FakePrinter(master_fd)
    printer.start()
    job_argv = ["--serial", serial_path, "--model", MODEL, "--text", TEXT]
    if args.server:
        port = free_port()
        start_server(serial_path, port)
        job_argv += ["--server-port", str(port)]
    else:
        job_argv += ["--no-server", "--serial-open-delay-ms", "0"]

    results = run_jobs(job_argv, args.jobs)
    time.sleep(0.2)
    printer.stop.set()
    printer.join()

    model = PrinterModelRegistry.load().get(MODEL)
    expected = cli.build_print_data(model, None, text_input=TEXT, pdf_page_gap_mm=0, feed_padding=0) * args.jobs
    print(f"mode: {'print server' if args.server else 'direct'}")
    for index, (exit_code, seconds) in enumerate(results, 1):
        print(f"job {index}: exit code {exit_code}, {seconds:.2f}s")
    print(f"bytes received: {len(printer.received)} / expected {len(expected)}")
    print(f"stream identical: {bytes(printer.received) == expected}")
    print(f"pause held for {printer.resumed_at - printer.paused_at:.2f}s, bytes received while paused: {printer.bytes_while_paused}")
    ok = all(exit_code == 0 for exit_code, _ in results) and bytes(printer.received) == expected
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
