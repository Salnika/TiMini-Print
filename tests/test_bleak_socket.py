from __future__ import annotations

import asyncio
import sys
import types
import unittest
from typing import Callable, List, Optional
from unittest.mock import patch

from timiniprint.transport.bluetooth.adapters.bleak_adapter import (
    PRINTER_NOTIFY_CHAR_UUID,
    PRINTER_WRITE_CHAR_UUID,
    _BleakSocket,
)

PAUSE = bytes.fromhex("51 78 ae 01 01 00 10 70 ff")
RESUME = bytes.fromhex("51 78 ae 01 01 00 00 00 ff")
STATE_REPLY = bytes.fromhex("51 78 a3 01 03 00 00 0e 28 00 ff")
MACOS_ADDRESS = "12345678-1234-1234-1234-123456789ABC"


def _char(uuid: str, *properties: str, max_write: int = 182) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        uuid=uuid,
        properties=list(properties),
        max_write_without_response_size=max_write,
    )


class _FakeClient:
    def __init__(self, characteristics: list, can_send: Optional[Callable[[], bool]] = None) -> None:
        self.services = [types.SimpleNamespace(characteristics=characteristics)]
        self.writes: List[tuple] = []
        self.notify_callback = None
        self.is_connected = True
        if can_send is not None:
            peripheral = types.SimpleNamespace(canSendWriteWithoutResponse=can_send)
            self._backend = types.SimpleNamespace(_peripheral=peripheral)

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        return None

    async def start_notify(self, char, callback) -> None:
        self.notify_callback = callback

    async def write_gatt_char(self, char, data, response) -> None:
        self.writes.append((char.uuid, bytes(data), response))


def _connect(client: _FakeClient, handler=None) -> _BleakSocket:
    fake_bleak = types.SimpleNamespace(BleakClient=lambda address: client, BleakScanner=None)
    sock = _BleakSocket()
    sock.set_message_handler(handler)
    with patch.dict(sys.modules, {"bleak": fake_bleak}):
        sock.connect((MACOS_ADDRESS, 1))
    return sock


class BleakSocketTests(unittest.TestCase):
    def tearDown(self) -> None:
        asyncio.set_event_loop(None)

    def test_writes_printer_channel_without_response_at_mtu_size(self) -> None:
        client = _FakeClient(
            [
                _char("0000ff01-0000-1000-8000-00805f9b34fb", "write"),
                _char(PRINTER_WRITE_CHAR_UUID, "write-without-response", "write", max_write=182),
                _char(PRINTER_NOTIFY_CHAR_UUID, "notify"),
            ]
        )
        sock = _connect(client)
        try:
            sock.sendall(b"x" * 400)
        finally:
            sock.close()

        self.assertEqual(
            [(uuid, len(data), response) for uuid, data, response in client.writes],
            [
                (PRINTER_WRITE_CHAR_UUID, 182, False),
                (PRINTER_WRITE_CHAR_UUID, 182, False),
                (PRINTER_WRITE_CHAR_UUID, 36, False),
            ],
        )

    def test_keeps_write_with_response_without_flow_control(self) -> None:
        client = _FakeClient([_char(PRINTER_WRITE_CHAR_UUID, "write-without-response", "write")])
        sock = _connect(client)
        try:
            sock.sendall(b"abc")
        finally:
            sock.close()

        self.assertEqual(client.writes, [(PRINTER_WRITE_CHAR_UUID, b"abc", True)])

    def test_holds_writes_until_printer_resumes(self) -> None:
        received = []
        client = _FakeClient(
            [
                _char(PRINTER_WRITE_CHAR_UUID, "write-without-response"),
                _char(PRINTER_NOTIFY_CHAR_UUID, "notify"),
            ]
        )
        sock = _connect(client, handler=received.append)
        try:
            client.notify_callback(None, bytearray(PAUSE))
            sock._loop.call_later(0.02, client.notify_callback, None, bytearray(RESUME))
            sock.sendall(b"abc")
        finally:
            sock.close()

        self.assertEqual([message.flow_paused for message in received], [True, False])
        self.assertEqual(client.writes, [(PRINTER_WRITE_CHAR_UUID, b"abc", False)])

    def test_fails_when_printer_never_resumes(self) -> None:
        client = _FakeClient(
            [
                _char(PRINTER_WRITE_CHAR_UUID, "write-without-response"),
                _char(PRINTER_NOTIFY_CHAR_UUID, "notify"),
            ]
        )
        sock = _connect(client)
        try:
            client.notify_callback(None, bytearray(PAUSE))
            with patch(
                "timiniprint.transport.bluetooth.adapters.bleak_adapter.FLOW_CONTROL_TIMEOUT_S", 0.01
            ), self.assertRaises(RuntimeError) as error:
                sock.sendall(b"abc")
        finally:
            sock.close()

        self.assertIn("paused", str(error.exception))
        self.assertEqual(client.writes, [])

    def test_waits_for_the_end_of_job_reply(self) -> None:
        client = _FakeClient(
            [
                _char(PRINTER_WRITE_CHAR_UUID, "write-without-response"),
                _char(PRINTER_NOTIFY_CHAR_UUID, "notify"),
            ]
        )
        sock = _connect(client)
        try:
            client.notify_callback(None, bytearray(STATE_REPLY))
            sock.clear_messages()
            sock.sendall(b"job")
            sock._loop.call_later(0.02, client.notify_callback, None, bytearray(RESUME + STATE_REPLY))
            replies = sock.wait_for_messages(0xA3, 1, 2.0)
            missing = sock.wait_for_messages(0xA3, 2, 0.05)
        finally:
            sock.close()

        self.assertEqual([reply.payload for reply in replies], [bytes([0x00, 0x0E, 0x28])])
        self.assertGreater(replies[0].received_at, 0)
        self.assertEqual(len(missing), 1)

    def test_reports_a_lost_link_instead_of_dropping_writes(self) -> None:
        client = _FakeClient(
            [
                _char(PRINTER_WRITE_CHAR_UUID, "write-without-response"),
                _char(PRINTER_NOTIFY_CHAR_UUID, "notify"),
            ]
        )
        sock = _connect(client)
        try:
            client.is_connected = False
            with self.assertRaises(RuntimeError) as error:
                sock.sendall(b"abc")
        finally:
            sock.close()

        self.assertIn("disconnected", str(error.exception))
        self.assertEqual(client.writes, [])

    def test_waits_for_corebluetooth_write_queue(self) -> None:
        polls = []

        def can_send() -> bool:
            polls.append(True)
            return len(polls) >= 3

        client = _FakeClient(
            [
                _char(PRINTER_WRITE_CHAR_UUID, "write-without-response"),
                _char(PRINTER_NOTIFY_CHAR_UUID, "notify"),
            ],
            can_send=can_send,
        )
        sock = _connect(client)
        try:
            sock.sendall(b"abc")
        finally:
            sock.close()

        self.assertEqual(len(polls), 3)
        self.assertEqual(client.writes, [(PRINTER_WRITE_CHAR_UUID, b"abc", False)])


if __name__ == "__main__":
    unittest.main()
