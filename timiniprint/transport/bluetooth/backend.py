from __future__ import annotations

import asyncio
import threading
import time
from typing import Callable, Iterable, Iterator, List, Optional, Tuple

from .adapters import _get_ble_adapter, _get_classic_adapter
from .constants import RFCOMM_CHANNELS, IS_WINDOWS
from .types import DeviceInfo, DeviceTransport, ScanFailure, SocketLike
from ..flow import iter_transfer_chunks
from ... import reporting
from ...protocol.responses import PrinterMessage


class SppBackend:
    def __init__(
        self,
        reporter: Optional[reporting.Reporter] = None,
        on_message: Optional[Callable[[PrinterMessage], None]] = None,
    ) -> None:
        self._sock: Optional[SocketLike] = None
        self._lock = threading.Lock()
        self._connected = False
        self._channel: Optional[int] = None
        self._transport: Optional[DeviceTransport] = None
        self._reporter = reporter
        self._on_message = on_message

    @staticmethod
    async def scan(timeout: float = 5.0) -> List[DeviceInfo]:
        devices, _failures = await SppBackend.scan_with_failures(timeout=timeout)
        return devices

    @staticmethod
    async def scan_with_failures(
        timeout: float = 5.0,
        include_classic: bool = True,
        include_ble: bool = True,
    ) -> Tuple[List[DeviceInfo], List[ScanFailure]]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None,
            _scan_blocking,
            timeout,
            include_classic,
            include_ble,
        )

    async def connect(self, device: DeviceInfo, pairing_hint: Optional[bool] = None) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._connect_blocking, device, pairing_hint)

    def is_connected(self) -> bool:
        return self._connected

    async def disconnect(self) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._disconnect_blocking)

    async def write(self, data: bytes, chunk_size: int, interval_ms: int) -> None:
        await self.write_iter((data,), chunk_size, interval_ms)

    async def write_iter(self, data_chunks: Iterable[bytes], chunk_size: int, interval_ms: int) -> None:
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(
            None,
            self._write_iter_blocking,
            data_chunks,
            chunk_size,
            interval_ms,
        )

    async def wait_for_messages(self, cmd: int, count: int, timeout: float) -> List[PrinterMessage]:
        """Wait for `count` printer messages with this command since the last write (BLE only)."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._wait_for_messages_blocking, cmd, count, timeout)

    def _wait_for_messages_blocking(self, cmd: int, count: int, timeout: float) -> List[PrinterMessage]:
        wait = getattr(self._sock, "wait_for_messages", None)
        if count <= 0 or not callable(wait):
            return []
        with self._lock:
            return wait(cmd, count, timeout)

    def _connect_blocking(self, device: DeviceInfo, pairing_hint: Optional[bool]) -> None:
        if self._connected:
            return
        adapter = _select_adapter(device.transport)
        if adapter is None:
            raise RuntimeError(f"{device.transport.value} Bluetooth is not supported on this platform")
        pair_error = None
        try:
            if pairing_hint and IS_WINDOWS:
                self._report_status(reporting.STATUS_PAIRING_CONFIRM)
            adapter.ensure_paired(device.address, pairing_hint)
        except Exception as exc:
            pair_error = exc
        channels = _resolve_rfcomm_channels(adapter, device.address)
        last_error = None
        for channel in channels:
            sock = None
            try:
                sock = adapter.create_socket(pairing_hint)
                set_timeout = getattr(sock, "settimeout", None)
                if callable(set_timeout):
                    set_timeout(8)
                set_message_handler = getattr(sock, "set_message_handler", None)
                if callable(set_message_handler) and self._on_message:
                    set_message_handler(self._on_message)
                sock.connect((device.address, channel))
                self._sock = sock
                self._connected = True
                self._channel = channel
                self._transport = device.transport
                return
            except Exception as exc:
                last_error = exc
                _safe_close(sock)
        if last_error and _is_timeout_error(last_error):
            if pair_error:
                raise RuntimeError(
                    "Bluetooth connection timed out. Pairing attempt failed: "
                    f"{pair_error}. Tried RFCOMM channels: {channels}."
                )
            raise RuntimeError(
                "Bluetooth connection timed out. Make sure the printer is on, in range, and paired. "
                f"Tried RFCOMM channels: {channels}."
            )
        detail = f"channels tried: {channels}"
        if pair_error:
            detail += f", pairing failed: {pair_error}"
        if last_error:
            detail += f", last error: {last_error}"
        raise RuntimeError("Bluetooth connection failed (" + detail + ")")

    def _report_status(self, key: str, **ctx) -> None:
        if self._reporter:
            self._reporter.status(key, **ctx)

    def _disconnect_blocking(self) -> None:
        if not self._sock:
            self._connected = False
            self._channel = None
            self._transport = None
            return
        try:
            self._sock.close()
        finally:
            self._sock = None
            self._connected = False
            self._channel = None
            self._transport = None

    def _write_blocking(self, data: bytes, chunk_size: int, interval_ms: int) -> None:
        self._write_iter_blocking((data,), chunk_size, interval_ms)

    def _write_iter_blocking(self, data_chunks: Iterable[bytes], chunk_size: int, interval_ms: int) -> None:
        if not self._sock or not self._connected:
            raise RuntimeError("Not connected to a Bluetooth device")
        if chunk_size <= 0:
            raise ValueError("chunk_size must be >= 1")
        interval = max(0.0, interval_ms / 1000.0)
        clear_messages = getattr(self._sock, "clear_messages", None)
        if callable(clear_messages):
            clear_messages()
        iterator = iter(data_chunks)
        try:
            for chunk in iter_transfer_chunks(iterator, chunk_size):
                with self._lock:
                    _send_all(self._sock, chunk)
                if interval:
                    time.sleep(interval)
        finally:
            _close_iterator(iterator)


def _scan_blocking(
    timeout: float,
    include_classic: bool,
    include_ble: bool,
) -> Tuple[List[DeviceInfo], List[ScanFailure]]:
    classic_devices: List[DeviceInfo] = []
    ble_devices: List[DeviceInfo] = []
    failures: List[ScanFailure] = []
    classic_failure: Optional[Exception] = None
    ble_failure: Optional[Exception] = None
    attempts = 0
    if include_classic:
        attempts += 1
        adapter = _get_classic_adapter()
        if adapter is None:
            classic_failure = RuntimeError("Classic Bluetooth not supported")
        else:
            try:
                classic_devices = adapter.scan_blocking(timeout)
            except Exception as exc:
                classic_failure = exc
    if include_ble:
        attempts += 1
        adapter = _get_ble_adapter()
        if adapter is None:
            ble_failure = RuntimeError("BLE Bluetooth not supported")
        else:
            try:
                ble_devices = adapter.scan_blocking(timeout)
            except Exception as exc:
                ble_failure = exc

    if classic_failure:
        failures.append(ScanFailure(DeviceTransport.CLASSIC, classic_failure))
    if ble_failure:
        failures.append(ScanFailure(DeviceTransport.BLE, ble_failure))

    devices = DeviceInfo.dedupe([*classic_devices, *ble_devices])
    if devices:
        return devices, failures

    if attempts and failures and len(failures) >= attempts:
        detail = "; ".join(f"{item.transport.value}: {item.error}" for item in failures)
        raise RuntimeError(f"Bluetooth scan failed ({detail})")
    return [], failures


def _select_adapter(transport: DeviceTransport):
    if transport == DeviceTransport.BLE:
        return _get_ble_adapter()
    return _get_classic_adapter()


def _safe_close(sock: Optional[SocketLike]) -> None:
    if not sock:
        return
    try:
        sock.close()
    except Exception:
        pass


def _send_all(sock: SocketLike, data: bytes) -> None:
    sendall = getattr(sock, "sendall", None)
    if callable(sendall):
        sendall(data)
        return
    send = getattr(sock, "send", None)
    if not callable(send):
        raise RuntimeError("Bluetooth socket does not support send")
    offset = 0
    while offset < len(data):
        sent = send(data[offset:])
        if not sent:
            raise RuntimeError("Bluetooth send failed")
        offset += sent


def _close_iterator(iterator: Iterator[bytes]) -> None:
    close = getattr(iterator, "close", None)
    if callable(close):
        close()


def _is_timeout_error(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    if isinstance(exc, OSError):
        if exc.errno in {60, 110, 10060}:
            return True
        winerror = getattr(exc, "winerror", None)
        if winerror in {60, 110, 10060}:
            return True
    return False


def _resolve_rfcomm_channels(adapter, address: str) -> List[int]:
    channel = adapter.resolve_rfcomm_channel(address)
    if getattr(adapter, "single_channel", False):
        return [channel or RFCOMM_CHANNELS[0]]
    if channel is None:
        return list(RFCOMM_CHANNELS)
    channels = [channel]
    for candidate in RFCOMM_CHANNELS:
        if candidate != channel:
            channels.append(candidate)
    return channels
