from __future__ import annotations

import asyncio
import unittest
import warnings
from typing import List, Optional
from unittest.mock import patch

from timiniprint.devices import DeviceResolver, PrinterModelRegistry
from timiniprint.transport.bluetooth import SppBackend
from timiniprint.transport.bluetooth.types import DeviceInfo, DeviceTransport

X6H_PRINTER = DeviceInfo(name="X6h-AF97", address="AA:00:00:00:00:01", transport=DeviceTransport.BLE)
UNKNOWN_PRINTER = DeviceInfo(name="ZZ-TEST-01", address="AA:00:00:00:00:02", transport=DeviceTransport.BLE)


def _resolve(devices: List[DeviceInfo], name: Optional[str], model_no: Optional[str] = None) -> DeviceInfo:
    async def fake_scan(timeout: float = 5.0) -> List[DeviceInfo]:
        return list(devices)

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        resolver = DeviceResolver(PrinterModelRegistry.load())
    with patch.object(SppBackend, "scan", new=fake_scan):
        return asyncio.run(resolver.resolve_printer_device(name, model_no=model_no))


class DeviceResolverTests(unittest.TestCase):
    def test_finds_x6h_by_advertised_name(self) -> None:
        self.assertEqual(_resolve([UNKNOWN_PRINTER, X6H_PRINTER], None), X6H_PRINTER)

    def test_forced_model_accepts_unrecognized_name(self) -> None:
        self.assertEqual(_resolve([UNKNOWN_PRINTER], "ZZ-TEST-01", model_no="X6h"), UNKNOWN_PRINTER)

    def test_unrecognized_name_requires_forced_model(self) -> None:
        with self.assertRaises(RuntimeError) as error:
            _resolve([UNKNOWN_PRINTER], "ZZ-TEST-01")
        self.assertIn("No supported printers found", str(error.exception))

    def test_forced_model_reports_missing_device(self) -> None:
        with self.assertRaises(RuntimeError) as error:
            _resolve([UNKNOWN_PRINTER], "Nope", model_no="X6h")
        self.assertIn("No device matches 'Nope'", str(error.exception))


if __name__ == "__main__":
    unittest.main()
