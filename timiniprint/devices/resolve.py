from __future__ import annotations

import re
from typing import Iterable, List, Optional

from ..transport.bluetooth import DeviceInfo, SppBackend
from ..transport.bluetooth.types import DeviceTransport
from .models import PrinterModel, PrinterModelMatch, PrinterModelMatchSource, PrinterModelRegistry

_ADDRESS_RE = re.compile(r"^([0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}$")
_UUID_RE = re.compile(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$")


class DeviceResolver:
    def __init__(self, registry: PrinterModelRegistry) -> None:
        self._registry = registry

    def filter_printer_devices(self, devices: Iterable[DeviceInfo]) -> List[DeviceInfo]:
        filtered = []
        for device in devices:
            if self._registry.detect_from_device_name(device.name or "", device.address):
                filtered.append(device)
        return filtered

    async def resolve_printer_device(
        self,
        name_or_address: Optional[str],
        transport: Optional[DeviceTransport] = None,
        model_no: Optional[str] = None,
    ) -> DeviceInfo:
        if transport == DeviceTransport.CLASSIC:
            all_devices, _ = await SppBackend.scan_with_failures(include_classic=True, include_ble=False)
        elif transport == DeviceTransport.BLE:
            all_devices, _ = await SppBackend.scan_with_failures(include_classic=False, include_ble=True)
        else:
            all_devices = await SppBackend.scan()
        if transport is None:
            all_devices = self._sort_devices(all_devices)
        devices = self.filter_printer_devices(all_devices)
        if name_or_address:
            device = self._select_device(devices, name_or_address)
            if device is None and model_no:
                # A forced model means the user knows this printer, even when its
                # advertised name is not in the registry.
                device = self._select_device(all_devices, name_or_address)
            if device is not None:
                return device
            if devices or model_no:
                raise RuntimeError(f"No device matches '{name_or_address}'")
            raise RuntimeError("No supported printers found")
        if not devices:
            raise RuntimeError("No supported printers found")
        return devices[0]

    def resolve_model(
        self, device_name: str, model_no: Optional[str] = None, address: Optional[str] = None
    ) -> PrinterModel:
        match = self.resolve_model_with_origin(device_name, model_no, address)
        return match.model

    def resolve_model_with_origin(
        self, device_name: str, model_no: Optional[str] = None, address: Optional[str] = None
    ) -> PrinterModelMatch:
        if model_no:
            model = self._registry.get(model_no)
            if not model:
                raise RuntimeError(f"Unknown printer model '{model_no}'")
            return PrinterModelMatch(model=model, source=PrinterModelMatchSource.MODEL_NO)
        match = self._registry.detect_with_origin(device_name, address)
        if match:
            return match
        raise RuntimeError("Printer model not detected from Bluetooth name")

    def require_model(self, model_no: Optional[str]) -> PrinterModel:
        if not model_no:
            raise RuntimeError("Serial printing requires --model (see --list-models)")
        model = self._registry.get(model_no)
        if not model:
            raise RuntimeError(f"Unknown printer model '{model_no}'")
        return model

    @staticmethod
    def _looks_like_address(value: str) -> bool:
        trimmed = value.strip()
        return bool(_ADDRESS_RE.match(trimmed) or _UUID_RE.match(trimmed))

    @staticmethod
    def _sort_devices(devices: Iterable[DeviceInfo]) -> List[DeviceInfo]:
        return sorted(
            list(devices),
            key=lambda item: (item.transport != DeviceTransport.CLASSIC, item.name or "", item.address),
        )

    def _select_device(self, devices: Iterable[DeviceInfo], name_or_address: str) -> Optional[DeviceInfo]:
        if self._looks_like_address(name_or_address):
            for device in devices:
                if device.address.lower() == name_or_address.lower():
                    return device
            return None
        target = name_or_address.lower()
        for device in devices:
            if (device.name or "").lower() == target:
                return device
        for device in devices:
            if target in (device.name or "").lower():
                return device
        return None
