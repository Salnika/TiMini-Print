from __future__ import annotations

import asyncio
import errno
import time
from typing import Any, Callable, Iterable, Iterator, Optional

from .flow import FLOW_CONTROL_TIMEOUT_S, iter_transfer_chunks
from ..protocol.responses import PrinterMessage, PrinterMessageParser

SERIAL_BAUD_RATE = 115200
DEFAULT_SERIAL_OPEN_DELAY_MS = 100


class SerialTransport:
    def __init__(
        self,
        port: str,
        baud_rate: int = SERIAL_BAUD_RATE,
        *,
        rtscts: bool = False,
        xonxoff: bool = False,
        dsrdtr: bool = False,
        dtr: bool = True,
        rts: bool = True,
        open_delay_ms: int = DEFAULT_SERIAL_OPEN_DELAY_MS,
        on_message: Optional[Callable[[PrinterMessage], None]] = None,
    ) -> None:
        self._port = port
        self._baud_rate = baud_rate
        self._rtscts = rtscts
        self._xonxoff = xonxoff
        self._dsrdtr = dsrdtr
        self._dtr = dtr
        self._rts = rts
        self._open_delay_ms = open_delay_ms
        self._on_message = on_message
        # Open port and its flow control while connected (see connect()).
        self._serial: Any = None
        self._flow: Optional[_SerialFlowControl] = None

    async def connect(self) -> None:
        """Open the port and keep it open across writes until disconnect()."""
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._connect_blocking)

    async def disconnect(self) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._disconnect_blocking)

    def is_connected(self) -> bool:
        return self._serial is not None

    async def write(self, data: bytes, chunk_size: int, interval_ms: int) -> None:
        await self.write_iter((data,), chunk_size, interval_ms)

    async def write_iter(self, data_chunks: Iterable[bytes], chunk_size: int, interval_ms: int) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._write_iter_blocking, data_chunks, chunk_size, interval_ms)

    def _write_blocking(self, data: bytes, chunk_size: int, interval_ms: int) -> None:
        self._write_iter_blocking((data,), chunk_size, interval_ms)

    def _connect_blocking(self) -> None:
        if self._serial is not None:
            return
        try:
            port = self._open_port()
        except Exception as exc:
            raise RuntimeError(f"Serial connection failed: {exc}") from exc
        self._serial = port
        self._flow = _SerialFlowControl(port, self._on_message)

    def _disconnect_blocking(self) -> None:
        port = self._serial
        self._serial = None
        self._flow = None
        if port is None:
            return
        try:
            port.close()
        except Exception:
            pass

    def _write_iter_blocking(self, data_chunks: Iterable[bytes], chunk_size: int, interval_ms: int) -> None:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be >= 1")
        interval = max(0.0, interval_ms / 1000.0)
        iterator = iter(data_chunks)
        try:
            if self._serial is not None and self._flow is not None:
                self._write_chunks(self._serial, self._flow, iterator, chunk_size, interval)
            else:
                with self._open_port() as ser:
                    flow = _SerialFlowControl(ser, self._on_message)
                    self._write_chunks(ser, flow, iterator, chunk_size, interval)
        except Exception as exc:
            raise RuntimeError(f"Serial connection failed: {exc}") from exc
        finally:
            self._close_iterator(iterator)

    def _open_port(self) -> Any:
        try:
            import serial
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("pyserial is required. Install with: pip install -r requirements.txt") from exc
        port = serial.Serial(
            self._port,
            self._baud_rate,
            timeout=1,
            write_timeout=5,
            rtscts=self._rtscts,
            xonxoff=self._xonxoff,
            dsrdtr=self._dsrdtr,
        )
        try:
            _set_modem_lines(port, dtr=self._dtr, rts=self._rts)
            if self._open_delay_ms > 0:
                time.sleep(self._open_delay_ms / 1000.0)
        except Exception:
            port.close()
            raise
        return port

    @staticmethod
    def _write_chunks(
        ser: Any,
        flow: _SerialFlowControl,
        iterator: Iterator[bytes],
        chunk_size: int,
        interval: float,
    ) -> None:
        for chunk in iter_transfer_chunks(iterator, chunk_size):
            flow.wait_until_ready()
            written = ser.write(chunk)
            if written != len(chunk):
                raise RuntimeError(f"Serial write incomplete: wrote {written} of {len(chunk)} bytes")
            if interval:
                time.sleep(interval)
        ser.flush()
        flow.poll()

    @staticmethod
    def _close_iterator(iterator: Iterator[bytes]) -> None:
        close = getattr(iterator, "close", None)
        if callable(close):
            close()


def _set_modem_lines(port: Any, dtr: bool, rts: bool) -> None:
    # Like pyserial's own open(), tolerate ports without modem control lines (ptys, some adapters).
    for name, value in (("dtr", dtr), ("rts", rts)):
        try:
            setattr(port, name, value)
        except OSError as exc:
            if exc.errno not in (errno.EINVAL, errno.ENOTTY):
                raise


class _SerialFlowControl:
    """Reads what the printer sends back and holds writes while it asks to pause."""

    def __init__(self, port: Any, on_message: Optional[Callable[[PrinterMessage], None]]) -> None:
        self._port = port
        self._on_message = on_message
        self._parser = PrinterMessageParser()
        self.paused = False

    def poll(self) -> None:
        waiting = self._port.in_waiting
        if waiting:
            self._feed(self._port.read(waiting))

    def wait_until_ready(self) -> None:
        self.poll()
        if not self.paused:
            return
        deadline = time.monotonic() + FLOW_CONTROL_TIMEOUT_S
        while self.paused:
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    f"Printer kept the transfer paused for more than {FLOW_CONTROL_TIMEOUT_S:.0f} s "
                    "(out of paper or cover open?)"
                )
            # Blocks up to the port read timeout instead of spinning.
            self._feed(self._port.read(1))
            self.poll()

    def _feed(self, data: bytes) -> None:
        for message in self._parser.feed(data):
            paused = message.flow_paused
            if paused is not None:
                self.paused = paused
            if self._on_message:
                self._on_message(message)
