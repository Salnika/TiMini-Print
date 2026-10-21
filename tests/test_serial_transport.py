from __future__ import annotations

import asyncio
import sys
import types
import unittest
from unittest.mock import patch

from timiniprint.transport.serial import SerialTransport

PAUSE = bytes.fromhex("51 78 ae 01 01 00 10 70 ff")
RESUME = bytes.fromhex("51 78 ae 01 01 00 00 00 ff")


class _FakeSerial:
    instances: list["_FakeSerial"] = []

    def __init__(
        self,
        port: str,
        baud_rate: int,
        *,
        timeout: int,
        write_timeout: int,
        rtscts: bool,
        xonxoff: bool,
        dsrdtr: bool,
    ) -> None:
        self.port = port
        self.baud_rate = baud_rate
        self.timeout = timeout
        self.write_timeout = write_timeout
        self.rtscts = rtscts
        self.xonxoff = xonxoff
        self.dsrdtr = dsrdtr
        self.dtr = None
        self.rts = None
        self.writes: list[bytes] = []
        self.flushed = False
        self.closed = False
        self.rx = bytearray()
        self.events: list[str] = []
        self.__class__.instances.append(self)

    def __enter__(self) -> "_FakeSerial":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False

    @property
    def in_waiting(self) -> int:
        return len(self.rx)

    def read(self, size: int = 1) -> bytes:
        data = bytes(self.rx[:size])
        del self.rx[:size]
        return data

    def write(self, chunk: bytes) -> int:
        self.writes.append(bytes(chunk))
        self.events.append(f"write:{bytes(chunk).decode()}")
        return len(chunk)

    def flush(self) -> None:
        self.flushed = True

    def close(self) -> None:
        self.closed = True


class _ShortWriteSerial(_FakeSerial):
    def write(self, chunk: bytes) -> int:
        self.writes.append(bytes(chunk))
        return max(0, len(chunk) - 1)


class _PausingSerial(_FakeSerial):
    """Asks to pause after the first write and resumes once the host waits for it."""

    def write(self, chunk: bytes) -> int:
        written = super().write(chunk)
        if len(self.writes) == 1:
            self.rx += PAUSE
        return written

    def read(self, size: int = 1) -> bytes:
        if not self.rx and self.writes and "resume" not in self.events:
            self.events.append("resume")
            self.rx += RESUME
        return super().read(size)


class _StuckSerial(_FakeSerial):
    def write(self, chunk: bytes) -> int:
        self.rx += PAUSE
        return super().write(chunk)


class SerialTransportTests(unittest.TestCase):
    def setUp(self) -> None:
        _FakeSerial.instances.clear()

    def test_write_iter_configures_serial_and_waits(self) -> None:
        fake_serial_module = types.SimpleNamespace(Serial=_FakeSerial)
        transport = SerialTransport(
            "/dev/cu.test",
            baud_rate=57600,
            rtscts=True,
            xonxoff=True,
            dsrdtr=True,
            open_delay_ms=250,
        )

        with patch.dict(sys.modules, {"serial": fake_serial_module}), patch(
            "timiniprint.transport.serial.time.sleep"
        ) as sleep:
            asyncio.run(transport.write_iter([b"abcdef"], 2, 4))

        self.assertEqual(len(_FakeSerial.instances), 1)
        instance = _FakeSerial.instances[0]
        self.assertEqual(instance.port, "/dev/cu.test")
        self.assertEqual(instance.baud_rate, 57600)
        self.assertTrue(instance.rtscts)
        self.assertTrue(instance.xonxoff)
        self.assertTrue(instance.dsrdtr)
        self.assertTrue(instance.dtr)
        self.assertTrue(instance.rts)
        self.assertEqual(instance.writes, [b"ab", b"cd", b"ef"])
        self.assertTrue(instance.flushed)
        self.assertEqual(sleep.call_args_list[0].args, (0.25,))

    def test_write_iter_raises_on_short_write(self) -> None:
        fake_serial_module = types.SimpleNamespace(Serial=_ShortWriteSerial)
        transport = SerialTransport("/dev/cu.test", baud_rate=115200, open_delay_ms=0)

        with patch.dict(sys.modules, {"serial": fake_serial_module}), patch(
            "timiniprint.transport.serial.time.sleep"
        ):
            with self.assertRaises(RuntimeError) as error:
                asyncio.run(transport.write_iter([b"abc"], 3, 0))

        self.assertIn("Serial write incomplete", str(error.exception))

    def test_write_iter_coalesces_packets_into_chunks(self) -> None:
        fake_serial_module = types.SimpleNamespace(Serial=_FakeSerial)
        transport = SerialTransport("/dev/cu.test", open_delay_ms=0)

        with patch.dict(sys.modules, {"serial": fake_serial_module}), patch(
            "timiniprint.transport.serial.time.sleep"
        ) as sleep:
            asyncio.run(transport.write_iter([b"ab", b"c", b"de", b"f"], 4, 4))

        self.assertEqual(_FakeSerial.instances[0].writes, [b"abcd", b"ef"])
        self.assertEqual(sleep.call_count, 2)

    def test_write_iter_waits_for_printer_resume(self) -> None:
        fake_serial_module = types.SimpleNamespace(Serial=_PausingSerial)
        received = []
        transport = SerialTransport("/dev/cu.test", open_delay_ms=0, on_message=received.append)

        with patch.dict(sys.modules, {"serial": fake_serial_module}), patch(
            "timiniprint.transport.serial.time.sleep"
        ):
            asyncio.run(transport.write_iter([b"abcdef"], 3, 0))

        instance = _FakeSerial.instances[0]
        self.assertEqual(instance.events, ["write:abc", "resume", "write:def"])
        self.assertEqual([message.flow_paused for message in received], [True, False])

    def test_write_iter_fails_when_printer_never_resumes(self) -> None:
        fake_serial_module = types.SimpleNamespace(Serial=_StuckSerial)
        transport = SerialTransport("/dev/cu.test", open_delay_ms=0)

        with patch.dict(sys.modules, {"serial": fake_serial_module}), patch(
            "timiniprint.transport.serial.time.sleep"
        ), patch("timiniprint.transport.serial.FLOW_CONTROL_TIMEOUT_S", 0.0):
            with self.assertRaises(RuntimeError) as error:
                asyncio.run(transport.write_iter([b"abcdef"], 3, 0))

        self.assertIn("paused", str(error.exception))
        self.assertEqual(_FakeSerial.instances[0].writes, [b"abc"])

    def test_connected_transport_keeps_one_port_open(self) -> None:
        fake_serial_module = types.SimpleNamespace(Serial=_FakeSerial)
        transport = SerialTransport("/dev/cu.test", open_delay_ms=250)

        async def run() -> None:
            await transport.connect()
            await transport.write_iter([b"abc"], 180, 0)
            await transport.write_iter([b"def"], 180, 0)
            self.assertTrue(transport.is_connected())
            await transport.disconnect()

        with patch.dict(sys.modules, {"serial": fake_serial_module}), patch(
            "timiniprint.transport.serial.time.sleep"
        ) as sleep:
            asyncio.run(run())

        self.assertEqual(len(_FakeSerial.instances), 1)
        instance = _FakeSerial.instances[0]
        self.assertEqual(instance.writes, [b"abc", b"def"])
        self.assertTrue(instance.closed)
        self.assertFalse(transport.is_connected())
        self.assertEqual(sleep.call_args_list[0].args, (0.25,))
        self.assertEqual(sleep.call_count, 1)

    def test_connect_failure_leaves_transport_disconnected(self) -> None:
        def refuse(*args, **kwargs):
            raise OSError("Resource busy")

        transport = SerialTransport("/dev/cu.test", open_delay_ms=0)
        with patch.dict(sys.modules, {"serial": types.SimpleNamespace(Serial=refuse)}):
            with self.assertRaises(RuntimeError) as error:
                asyncio.run(transport.connect())

        self.assertIn("Resource busy", str(error.exception))
        self.assertFalse(transport.is_connected())


if __name__ == "__main__":
    unittest.main()
