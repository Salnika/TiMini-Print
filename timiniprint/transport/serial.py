from __future__ import annotations

import asyncio
import time
from typing import Iterable, Iterator, Union

SERIAL_BAUD_RATE = 115200
_BytesLike = Union[bytes, bytearray, memoryview]


class SerialTransport:
    def __init__(self, port: str, baud_rate: int = SERIAL_BAUD_RATE) -> None:
        self._port = port
        self._baud_rate = baud_rate

    async def write(self, data: bytes, chunk_size: int, interval_ms: int) -> None:
        await self.write_iter((data,), chunk_size, interval_ms)

    async def write_iter(self, data_chunks: Iterable[bytes], chunk_size: int, interval_ms: int) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._write_iter_blocking, data_chunks, chunk_size, interval_ms)

    def _write_blocking(self, data: bytes, chunk_size: int, interval_ms: int) -> None:
        self._write_iter_blocking((data,), chunk_size, interval_ms)

    def _write_iter_blocking(self, data_chunks: Iterable[bytes], chunk_size: int, interval_ms: int) -> None:
        try:
            import serial
        except Exception as exc:  # pragma: no cover
            raise RuntimeError("pyserial is required. Install with: pip install -r requirements.txt") from exc
        if chunk_size <= 0:
            raise ValueError("chunk_size must be >= 1")
        interval = max(0.0, interval_ms / 1000.0)
        iterator = iter(data_chunks)
        try:
            with serial.Serial(self._port, self._baud_rate, timeout=1, write_timeout=5) as ser:
                for chunk in self._iter_transfer_chunks(iterator, chunk_size):
                    ser.write(chunk)
                    if interval:
                        time.sleep(interval)
                ser.flush()
        except Exception as exc:
            raise RuntimeError(f"Serial connection failed: {exc}") from exc
        finally:
            self._close_iterator(iterator)

    @staticmethod
    def _iter_transfer_chunks(data_chunks: Iterable[bytes], chunk_size: int) -> Iterator[_BytesLike]:
        for data in data_chunks:
            if not data:
                continue
            if not isinstance(data, (bytes, bytearray, memoryview)):
                raise TypeError(f"Expected bytes-like chunk, got {type(data).__name__}")
            offset = 0
            while offset < len(data):
                yield data[offset : offset + chunk_size]
                offset += chunk_size

    @staticmethod
    def _close_iterator(iterator: Iterator[bytes]) -> None:
        close = getattr(iterator, "close", None)
        if callable(close):
            close()
