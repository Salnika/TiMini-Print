#!/usr/bin/env python3
"""Non-printing probe for an X6h/X6H printer.

- BLE: scans for advertisements whose name starts with "X6" and, with --gatt,
  connects and dumps the GATT table (services, characteristics, properties, MTU).
- Serial: opens the SPP serial port, times the connection, sends the device
  state query (0xA3, already sent at the end of every print job) and dumps the
  raw reply. Nothing is printed and no paper is moved.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from timiniprint.protocol.commands import dev_state_cmd  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Probe an X6h/X6H printer without printing")
    parser.add_argument("--ble-scan", action="store_true", help="Scan BLE advertisements for X6* devices")
    parser.add_argument("--gatt", action="store_true", help="With --ble-scan: connect and dump the GATT table")
    parser.add_argument("--serial", metavar="PATH", help="SPP serial port to probe (e.g. /dev/cu.X6h-AF97)")
    parser.add_argument("--timeout", type=float, default=6.0, help="BLE scan timeout in seconds")
    parser.add_argument("--open-delay", type=float, default=0.0, help="Seconds to watch the serial link before sending 0xA3")
    parser.add_argument("--wait", type=float, default=2.0, help="Seconds to wait for the 0xA3 reply")
    return parser.parse_args()


async def ble_probe(timeout: float, dump_gatt: bool) -> None:
    from bleak import BleakClient, BleakScanner

    start = time.perf_counter()
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    print(f"[ble] scan finished in {time.perf_counter() - start:.1f}s, {len(found)} devices seen")
    matches = []
    for device, adv in found.values():
        name = adv.local_name or device.name or ""
        if name.upper().startswith("X6"):
            matches.append(device)
            print(
                f"[ble] {name} address={device.address} rssi={adv.rssi} "
                f"services={adv.service_uuids} manufacturer_ids={list(adv.manufacturer_data)}"
            )
    if not matches:
        print("[ble] no X6* device advertising over BLE")
        return
    if not dump_gatt:
        return
    start = time.perf_counter()
    async with BleakClient(matches[0]) as client:
        print(f"[ble] connected + services discovered in {time.perf_counter() - start:.2f}s, mtu_size={client.mtu_size}")
        for service in client.services:
            print(f"[ble] service {service.uuid}")
            for char in service.characteristics:
                print(f"[ble]   char {char.uuid} props={char.properties}")


def serial_probe(path: str, open_delay: float, wait: float) -> None:
    import serial

    start = time.perf_counter()
    with serial.Serial(path, 115200, timeout=0.1, write_timeout=5) as port:
        print(f"[serial] open {path}: {time.perf_counter() - start:.2f}s")
        _watch(port, open_delay, start)
        port.write(dev_state_cmd(False))
        print(f"[serial] {time.perf_counter() - start:5.2f}s 0xA3 sent")
        reply = _watch(port, wait, start)
        print(f"[serial] 0xA3 reply: {reply.hex(' ') or '(none)'}")
    print(f"[serial] total incl. close: {time.perf_counter() - start:.2f}s")


def _watch(port, seconds: float, start: float) -> bytes:
    """Read for `seconds`, logging modem line changes (link state) and received bytes."""
    received = b""
    last_lines = None
    deadline = time.perf_counter() + seconds
    while True:
        lines = _modem_lines(port)
        if lines != last_lines:
            print(f"[serial] {time.perf_counter() - start:5.2f}s {lines}")
            last_lines = lines
        if time.perf_counter() >= deadline:
            return received
        data = port.read(64)
        if data:
            print(f"[serial] {time.perf_counter() - start:5.2f}s received {data.hex(' ')}")
            received += data


def _modem_lines(port) -> str:
    try:
        return f"CTS={int(port.cts)} DSR={int(port.dsr)} CD={int(port.cd)} RI={int(port.ri)}"
    except OSError as exc:
        return f"modem lines unavailable ({exc})"


def main() -> int:
    args = parse_args()
    if not args.ble_scan and not args.serial:
        print("Nothing to do: pass --ble-scan and/or --serial PATH", file=sys.stderr)
        return 2
    if args.ble_scan:
        asyncio.run(ble_probe(args.timeout, args.gatt))
    if args.serial:
        serial_probe(args.serial, args.open_delay, args.wait)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
