from __future__ import annotations

import unittest
from typing import List, Optional
from unittest.mock import patch

from timiniprint.transport.bluetooth import backend
from timiniprint.transport.bluetooth.types import DeviceInfo, DeviceTransport


class _FakeAdapter:
    def __init__(self, devices: Optional[List[DeviceInfo]] = None, error: Optional[Exception] = None) -> None:
        self._devices = devices or []
        self._error = error

    def scan_blocking(self, timeout: float) -> list[DeviceInfo]:
        if self._error is not None:
            raise self._error
        return list(self._devices)


class BluetoothScanBackendTests(unittest.TestCase):
    def test_scan_merges_classic_and_ble_results(self) -> None:
        classic_devices = [
            DeviceInfo(name="ClassicOne", address="AA:00:00:00:00:01", transport=DeviceTransport.CLASSIC)
        ]
        ble_devices = [
            DeviceInfo(name="BleOne", address="AA:00:00:00:00:02", transport=DeviceTransport.BLE)
        ]
        with patch.object(backend, "_get_classic_adapter", return_value=_FakeAdapter(classic_devices)), patch.object(
            backend, "_get_ble_adapter", return_value=_FakeAdapter(ble_devices)
        ):
            devices, failures = backend._scan_blocking(1.0, include_classic=True, include_ble=True)

        self.assertEqual({device.address for device in devices}, {"AA:00:00:00:00:01", "AA:00:00:00:00:02"})
        self.assertEqual(failures, [])

    def test_scan_keeps_partial_success_with_failures(self) -> None:
        with patch.object(
            backend, "_get_classic_adapter", return_value=_FakeAdapter(error=RuntimeError("classic failed"))
        ), patch.object(
            backend,
            "_get_ble_adapter",
            return_value=_FakeAdapter(
                [
                    DeviceInfo(
                        name="BleOnly",
                        address="AA:00:00:00:00:03",
                        transport=DeviceTransport.BLE,
                    )
                ]
            ),
        ):
            devices, failures = backend._scan_blocking(1.0, include_classic=True, include_ble=True)

        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].address, "AA:00:00:00:00:03")
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0].transport, DeviceTransport.CLASSIC)

    def test_scan_raises_when_all_transports_fail(self) -> None:
        with patch.object(
            backend, "_get_classic_adapter", return_value=_FakeAdapter(error=RuntimeError("classic failed"))
        ), patch.object(
            backend, "_get_ble_adapter", return_value=_FakeAdapter(error=RuntimeError("ble failed"))
        ):
            with self.assertRaises(RuntimeError) as error:
                backend._scan_blocking(1.0, include_classic=True, include_ble=True)

        message = str(error.exception).lower()
        self.assertIn("classic", message)
        self.assertIn("ble", message)


if __name__ == "__main__":
    unittest.main()
