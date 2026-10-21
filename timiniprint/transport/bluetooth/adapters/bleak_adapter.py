"""Bluetooth Low Energy adapter using bleak for BLE communication."""
from __future__ import annotations

import asyncio
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from .base import _BleBluetoothAdapter
from ..constants import IS_MACOS
from ..types import DeviceInfo, DeviceTransport, SocketLike
from ...flow import FLOW_CONTROL_TIMEOUT_S
from ....protocol.responses import PrinterMessage, PrinterMessageParser

# Data and status channels of the 0xAE30 service exposed by these printers.
PRINTER_WRITE_CHAR_UUID = "0000ae01-0000-1000-8000-00805f9b34fb"
PRINTER_NOTIFY_CHAR_UUID = "0000ae02-0000-1000-8000-00805f9b34fb"
MAX_GATT_WRITE_SIZE = 512
WRITE_QUEUE_WAIT_S = 1.0


def _missing_bleak_error() -> RuntimeError:
    return RuntimeError(
        "bleak is required for BLE Bluetooth support. Install it with: pip install bleak"
    )


class _BleakSocket:
    """Socket-like wrapper around a bleak BLE client for GATT write operations."""

    def __init__(self, pairing_hint: Optional[bool] = None) -> None:
        self._client: Any = None
        self._write_char: Any = None
        self._write_with_response = False
        self._address: Optional[str] = None
        self._connected = False
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._timeout = 30.0
        self._pairing_hint = pairing_hint is True and not IS_MACOS
        self._parser = PrinterMessageParser()
        self._message_handler: Optional[Callable[[PrinterMessage], None]] = None
        # Set while the printer accepts data; None when flow control is unavailable.
        self._resume: Optional[asyncio.Event] = None
        # Printer messages since clear_messages(); None when notifications are unavailable.
        self._messages: List[PrinterMessage] = []
        self._message_arrived: Optional[asyncio.Event] = None

    def settimeout(self, timeout: float) -> None:
        """Set socket timeout (stored for use in async operations)."""
        self._timeout = timeout

    def set_message_handler(self, handler: Optional[Callable[[PrinterMessage], None]]) -> None:
        """Receive every message the printer sends (flow control, status replies)."""
        self._message_handler = handler

    def clear_messages(self) -> None:
        self._messages.clear()

    def wait_for_messages(self, cmd: int, count: int, timeout: float) -> List[PrinterMessage]:
        """Wait until `count` messages with this command arrived since clear_messages().

        Returns the matching messages, fewer than `count` on timeout.
        """
        if not self._loop or not self._connected or self._message_arrived is None:
            return []
        return self._loop.run_until_complete(self._wait_for_messages(cmd, count, timeout))

    def connect(self, address_channel: Tuple[str, int]) -> None:
        """Connect to a BLE device.
        
        Args:
            address_channel: Tuple of (address, channel). Channel is ignored for BLE.
                           Address can be MAC address or macOS UUID.
        """
        address, _ = address_channel
        self._address = address

        try:
            self._loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self._loop)
            self._loop.run_until_complete(self._connect_async(address))
        except Exception:
            self._cleanup_loop()
            raise

    async def _connect_async(self, address: str) -> None:
        """Async connection to BLE device."""
        try:
            from bleak import BleakClient, BleakScanner
        except ImportError as exc:
            raise _missing_bleak_error() from exc

        # On macOS, we might have a UUID instead of MAC address
        # Try to find the device first
        device = None
        
        # Check if address looks like a UUID (macOS style) or MAC address
        is_uuid = len(address) == 36 and address.count("-") == 4
        
        if is_uuid:
            # Direct connection with UUID
            self._client = BleakClient(address)
        else:
            # Try to find device by MAC address through scanning
            devices = await BleakScanner.discover(timeout=5.0)
            for dev in devices:
                # On macOS, dev.address is a UUID, but we can check metadata
                if hasattr(dev, "details") and dev.details:
                    # Try to match by name or address in metadata
                    pass
                # Also check if the name matches (some devices include MAC in name)
                if dev.address.upper() == address.upper():
                    device = dev
                    break
                if dev.name and address.upper() in dev.name.upper():
                    device = dev
                    break
            
            if device:
                self._client = BleakClient(device)
            else:
                # Try connecting directly with the address anyway
                self._client = BleakClient(address)

        try:
            await self._client.connect()
            self._connected = True
        except Exception as exc:
            raise RuntimeError(f"Failed to connect to BLE device {address}: {exc}") from exc

        # Pair on platforms that support it if hinted.
        if self._pairing_hint:
            await self._pair_if_supported()

        # Discover services and find write characteristic
        self._write_char = await self._find_write_characteristic()
        if not self._write_char:
            await self._client.disconnect()
            self._connected = False
            raise RuntimeError(
                f"Could not find a writable GATT characteristic on device {address}. "
                "The device may not support BLE printing, or uses unknown UUIDs."
            )
        props = self._write_char.properties
        flow_control = await self._start_flow_control()
        # Without printer flow control, write-with-response is the only pacing left.
        prefer_fast = flow_control or "write" not in props
        self._write_with_response = not (prefer_fast and "write-without-response" in props)

    async def _find_write_characteristic(self) -> Optional[Any]:
        """Find a suitable write characteristic on the connected device."""
        if not self._client or not self._connected:
            return None

        services = self._client.services

        for service in services:
            for char in service.characteristics:
                props = char.properties
                if char.uuid.lower() == PRINTER_WRITE_CHAR_UUID and (
                    "write" in props or "write-without-response" in props
                ):
                    return char

        # Unknown layout: first writable characteristic, write-with-response first.
        for service in services:
            for char in service.characteristics:
                props = char.properties
                if "write" in props:
                    return char
        for service in services:
            for char in service.characteristics:
                props = char.properties
                if "write-without-response" in props:
                    return char

        return None

    def send(self, data: bytes) -> int:
        """Send data to the BLE device."""
        if not self._connected or not self._client:
            raise RuntimeError("Not connected to BLE device")
        if not self._loop:
            raise RuntimeError("Event loop not initialized")

        try:
            self._loop.run_until_complete(self._send_async(data))
            return len(data)
        except Exception as exc:
            raise RuntimeError(f"BLE write failed: {exc}") from exc

    def sendall(self, data: bytes) -> None:
        """Send all data to the BLE device."""
        self.send(data)

    async def _send_async(self, data: bytes) -> None:
        """Async send data via GATT writes sized to the negotiated MTU."""
        if not self._write_char:
            raise RuntimeError("No write characteristic available")

        chunk_size = self._write_size()
        for i in range(0, len(data), chunk_size):
            await self._wait_until_ready()
            # Writes without response to a lost link are silently dropped (CoreBluetooth),
            # so check the link: the error lets callers reconnect.
            if not self._client.is_connected:
                self._connected = False
                raise RuntimeError("BLE device disconnected")
            await self._client.write_gatt_char(
                self._write_char,
                data[i : i + chunk_size],
                response=self._write_with_response,
            )

    def _write_size(self) -> int:
        size = getattr(self._write_char, "max_write_without_response_size", 20) or 20
        return max(20, min(int(size), MAX_GATT_WRITE_SIZE))

    async def _start_flow_control(self) -> bool:
        """Subscribe to the printer status channel, which carries pause/resume requests."""
        notify_char = next(
            (
                char
                for service in self._client.services
                for char in service.characteristics
                if char.uuid.lower() == PRINTER_NOTIFY_CHAR_UUID
                and ("notify" in char.properties or "indicate" in char.properties)
            ),
            None,
        )
        if notify_char is None:
            return False
        self._resume = asyncio.Event()
        self._resume.set()
        self._message_arrived = asyncio.Event()
        try:
            await self._client.start_notify(notify_char, self._on_notification)
        except Exception:
            self._resume = None
            self._message_arrived = None
            return False
        return True

    def _on_notification(self, _sender: Any, data: bytearray) -> None:
        for message in self._parser.feed(bytes(data)):
            paused = message.flow_paused
            if paused is not None and self._resume is not None:
                if paused:
                    self._resume.clear()
                else:
                    self._resume.set()
            self._messages.append(message)
            if self._message_arrived is not None:
                self._message_arrived.set()
            if self._message_handler:
                self._message_handler(message)

    async def _wait_for_messages(self, cmd: int, count: int, timeout: float) -> List[PrinterMessage]:
        assert self._message_arrived is not None
        deadline = time.monotonic() + timeout
        while True:
            matches = [message for message in self._messages if message.cmd == cmd]
            remaining = deadline - time.monotonic()
            if len(matches) >= count or remaining <= 0:
                return matches
            self._message_arrived.clear()
            try:
                await asyncio.wait_for(self._message_arrived.wait(), remaining)
            except asyncio.TimeoutError:
                pass

    async def _wait_until_ready(self) -> None:
        if self._resume is not None and not self._resume.is_set():
            try:
                await asyncio.wait_for(self._resume.wait(), FLOW_CONTROL_TIMEOUT_S)
            except asyncio.TimeoutError:
                raise RuntimeError(
                    f"Printer kept the transfer paused for more than {FLOW_CONTROL_TIMEOUT_S:.0f} s "
                    "(out of paper or cover open?)"
                ) from None
        if not self._write_with_response:
            await self._wait_for_write_queue()

    async def _wait_for_write_queue(self) -> None:
        """Wait until CoreBluetooth accepts another write-without-response.

        bleak does not check this on macOS, and CoreBluetooth silently drops writes
        once its queue is full. Other backends have no such attribute.
        """
        peripheral = getattr(getattr(self._client, "_backend", None), "_peripheral", None)
        can_send = getattr(peripheral, "canSendWriteWithoutResponse", None)
        if not callable(can_send):
            return
        deadline = time.monotonic() + WRITE_QUEUE_WAIT_S
        while not can_send() and time.monotonic() < deadline:
            await asyncio.sleep(0.002)

    async def _pair_if_supported(self) -> None:
        pair = getattr(self._client, "pair", None)
        if not callable(pair):
            return
        try:
            result = await pair()
        except Exception as exc:
            raise RuntimeError(f"BLE pairing failed: {exc}") from exc
        if result is False:
            raise RuntimeError("BLE pairing failed")

    def close(self) -> None:
        """Close the BLE connection."""
        if self._loop and self._client and self._connected:
            try:
                self._loop.run_until_complete(self._client.disconnect())
            except Exception:
                pass
        self._connected = False
        self._cleanup_loop()

    def _cleanup_loop(self) -> None:
        """Clean up the event loop."""
        if self._loop:
            try:
                self._loop.close()
            except Exception:
                pass
            self._loop = None


class _BleakBleAdapter(_BleBluetoothAdapter):
    """Bluetooth Low Energy adapter using bleak for GATT writes."""

    def __init__(self) -> None:
        self._device_cache: Dict[str, DeviceInfo] = {}

    def scan_blocking(self, timeout: float) -> List[DeviceInfo]:
        """Scan for BLE devices."""
        try:
            from bleak import BleakScanner
        except ImportError as exc:
            raise _missing_bleak_error() from exc

        async def scan() -> List[DeviceInfo]:
            devices = await BleakScanner.discover(timeout=timeout)
            results = []
            for device in devices:
                name = device.name or ""
                results.append(
                    DeviceInfo(
                        name=name,
                        address=device.address,
                        paired=None,
                        transport=DeviceTransport.BLE,
                    )
                )
            return results

        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                devices = loop.run_until_complete(scan())
            finally:
                loop.close()
        except Exception as exc:
            raise RuntimeError(f"BLE scan failed: {exc}") from exc

        # Cache devices for later connection
        for device in devices:
            self._device_cache[device.address] = device

        return devices

    def create_socket(self, pairing_hint: Optional[bool] = None) -> SocketLike:
        """Create a BLE socket-like object for communication."""
        return _BleakSocket(pairing_hint=pairing_hint)

    def ensure_paired(self, address: str, pairing_hint: Optional[bool] = None) -> None:
        # BLE pairing is handled during connect if requested and supported.
        return None
