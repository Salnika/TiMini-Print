#!/usr/bin/env python3
"""Benchmark the receipt pipeline (render -> encode -> transfer pacing) for the X6H.

No printer is needed: this measures CPU time of each stage, payload size, and the
minimum time spent in transport sleeps with the current settings. It also runs a
prototype encoder working on packed bytes and checks byte-for-byte parity.
"""
from __future__ import annotations

import math
import os
import re
import sys
import tempfile
import time
import warnings

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

_t = time.perf_counter()
from PIL import Image  # noqa: E402

IMPORT_PIL_S = time.perf_counter() - _t
_t = time.perf_counter()
from timiniprint.app import cli  # noqa: E402,F401

IMPORT_CLI_S = time.perf_counter() - _t

from timiniprint.devices import DeviceResolver, PrinterModelRegistry  # noqa: E402
from timiniprint.protocol import iter_job  # noqa: E402
from timiniprint.protocol.commands import (  # noqa: E402
    blackening_cmd,
    dev_state_cmd,
    energy_cmd,
    feed_paper_cmd,
    make_packet,
    paper_cmd,
    print_mode_cmd,
)
from timiniprint.protocol.encoding import encode_run  # noqa: E402
from timiniprint.rendering.converters.text import TextConverter  # noqa: E402
from timiniprint.rendering.fonts import find_monospace_bold_font  # noqa: E402
from timiniprint.rendering.renderer import image_to_bw_pixels  # noqa: E402
from timiniprint.transport.bluetooth.types import DeviceInfo, DeviceTransport  # noqa: E402
from timiniprint.transport.flow import iter_transfer_chunks  # noqa: E402

RECEIPT = """\
           CAFE DU COIN
   12 rue de la Paix 75002 Paris
      SIRET 123 456 789 00012
-----------------------------------
21/10/2026 14:32     Ticket #000123
-----------------------------------
2 x Cafe expresso             3,00
1 x Croissant                 1,20
1 x Jus d'orange presse       3,50
1 x Pain au chocolat          1,40
1 x Eau minerale 50cl         2,00
1 x Salade composee          12,50
1 x Tarte du jour             4,80
-----------------------------------
TOTAL TTC                    28,40
  dont TVA 10%                2,58
Paiement CB                  28,40
-----------------------------------
       Merci et a bientot !
"""

RUN_RE = re.compile(r"0+|1+")
INVERT_MSB = bytes((~b) & 0xFF for b in range(256))
INVERT_LSB = bytes(int(f"{(~b) & 0xFF:08b}"[::-1], 2) for b in range(256))


def timed(label: str, func, *args, **kwargs):
    start = time.perf_counter()
    result = func(*args, **kwargs)
    elapsed = time.perf_counter() - start
    print(f"  {label:<44} {elapsed * 1000:8.1f} ms")
    return result, elapsed


def fast_iter_line_packets(img: Image.Image, speed: int, lsb_first: bool, new_format: bool):
    """Prototype: same packets as iter_line_packets, computed from packed bytes."""
    mono = img if img.mode == "1" else img.convert("1")
    width, height = mono.size
    width_bytes = width // 8
    packed = mono.tobytes()
    black_msb = packed.translate(INVERT_MSB)
    raw_rows = packed.translate(INVERT_LSB) if lsb_first else black_msb
    zero_row = bytes(width_bytes)
    blank_rle = bytes(encode_run(0, width))
    for row in range(height):
        start = row * width_bytes
        row_bits = black_msb[start : start + width_bytes]
        if row_bits == zero_row:
            rle = blank_rle
        else:
            bit_str = format(int.from_bytes(row_bits, "big"), f"0{width}b")
            out = bytearray()
            for match in RUN_RE.finditer(bit_str):
                color = 1 if bit_str[match.start()] == "1" else 0
                count = match.end() - match.start()
                while count > 127:
                    out.append((color << 7) | 127)
                    count -= 127
                if count:
                    out.append((color << 7) | count)
            rle = bytes(out)
        if len(rle) <= width_bytes:
            yield make_packet(0xBF, rle, new_format)
        else:
            yield make_packet(0xA2, raw_rows[start : start + width_bytes], new_format)
        if (row + 1) % 200 == 0:
            yield feed_paper_cmd(speed, new_format)


def fast_job(img, model, blackening: int, feed_padding: int) -> bytes:
    nf = model.new_format
    parts = [
        blackening_cmd(blackening, nf),
        energy_cmd(model.text_energy, nf),
        print_mode_cmd(True, nf),
        feed_paper_cmd(model.text_print_speed, nf),
    ]
    parts.extend(fast_iter_line_packets(img, model.text_print_speed, not model.a4xii, nf))
    parts += [
        feed_paper_cmd(feed_padding, nf),
        paper_cmd(model.dev_dpi, nf),
        paper_cmd(model.dev_dpi, nf),
        feed_paper_cmd(feed_padding, nf),
        dev_state_cmd(nf),
    ]
    return b"".join(parts)


def ble_writes_current(packets, outer: int, inner: int):
    """Count GATT writes and outer sends done by the BLE path before coalescing."""
    gatt_writes = 0
    outer_sends = 0
    for packet in packets:
        for offset in range(0, len(packet), outer):
            piece = packet[offset : offset + outer]
            outer_sends += 1
            gatt_writes += math.ceil(len(piece) / inner)
    return gatt_writes, outer_sends


def main() -> int:
    print("== Imports ==")
    print(f"  {'import PIL':<44} {IMPORT_PIL_S * 1000:8.1f} ms")
    print(f"  {'import timiniprint.app.cli':<44} {IMPORT_CLI_S * 1000:8.1f} ms")
    _bleak, _ = timed("import bleak (macOS: pyobjc CoreBluetooth)", __import__, "bleak")

    print("\n== Model registry / X6H detection ==")
    PrinterModelRegistry._cache.clear()
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        registry, _ = timed("PrinterModelRegistry.load()", PrinterModelRegistry.load)
    print(f"  registry warnings emitted at load: {len(captured)}")
    model = registry.get("X6H")
    print(
        f"  X6H profile: width={model.width} dpi={model.dev_dpi} speed={model.text_print_speed} "
        f"text_energy={model.text_energy} mtu={model.img_mtu} interval_ms={model.interval_ms} "
        f"compress={model.new_compress} new_format={model.new_format}"
    )
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        detected = registry.detect_from_device_name("X6h-AF97", "AA:BB:CC:DD:EE:FF")
        kept = DeviceResolver(registry).filter_printer_devices(
            [DeviceInfo(name="X6h-AF97", address="AA:BB:CC:DD:EE:FF", transport=DeviceTransport.BLE)]
        )
    print(f"  detect_from_device_name('X6h-AF97') -> {detected.model_no if detected else None}")
    print(f"  filter_printer_devices keeps X6h-AF97 -> {bool(kept)} ({len(captured)} warnings)")

    print("\n== Rendering (default CLI text path) ==")
    timed("find_monospace_bold_font() (fc-match)", find_monospace_bold_font)
    width = model.width - (model.width % 8)
    with tempfile.TemporaryDirectory() as tmp_dir:
        path = os.path.join(tmp_dir, "receipt.txt")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(RECEIPT)
        pages, render_s = timed("TextConverter.load() (font fit + draw)", TextConverter().load, path, width)
    img = pages[0].image
    print(f"  image: {img.width}x{img.height} px = {img.height / (model.dev_dpi / 25.4):.0f} mm of paper")
    pixels, bw_s = timed("image_to_bw_pixels()", image_to_bw_pixels, img, False)

    def run_current():
        return list(
            iter_job(
                pixels,
                width,
                is_text=True,
                speed=model.text_print_speed,
                energy=model.text_energy,
                blackening=3,
                compress=model.new_compress,
                lsb_first=not model.a4xii,
                new_format=model.new_format,
                feed_padding=0,
                dev_dpi=model.dev_dpi,
            )
        )

    packets, encode_s = timed("iter_job() encode (pure Python per pixel)", run_current)
    payload = b"".join(packets)
    fast_payload, fast_s = timed("prototype encode from packed bytes", fast_job, img, model, 3, 0)
    print(f"  prototype parity with current payload: {fast_payload == payload}")
    print(f"  pixel->bytes total: current {((bw_s + encode_s) * 1000):.1f} ms vs prototype {fast_s * 1000:.1f} ms")

    print("\n== Payload ==")
    rows = img.height
    blank_rows = sum(1 for r in range(rows) if not any(pixels[r * width : (r + 1) * width]))
    rle_packets = sum(1 for p in packets if p[2] == 0xBF)
    raw_packets = sum(1 for p in packets if p[2] == 0xA2)
    blank_bytes = blank_rows * len(make_packet(0xBF, bytes(encode_run(0, width)), False))
    print(f"  total bytes: {len(payload)}  packets: {len(packets)}  (uncompressed would be ~{rows * (width // 8 + 8)})")
    print(f"  rows: {rows}  RLE rows: {rle_packets}  raw rows: {raw_packets}  blank rows: {blank_rows}")
    print(f"  bytes spent on blank rows: {blank_bytes} ({100 * blank_bytes / len(payload):.0f}% of payload)")

    print("\n== Transport pacing (sleeps only, radio time excluded) ==")
    mtu = model.img_mtu
    interval = model.interval_ms / 1000.0
    gatt_writes, outer_sends = ble_writes_current(packets, mtu, 20)
    writes = list(iter_transfer_chunks(packets, mtu))
    print(f"  before: one write per packet -> {outer_sends} writes; now coalesced at {mtu} B -> {len(writes)} writes")
    print(
        f"  BLE before: {gatt_writes} GATT writes of <=20 B, 50 ms sleep each "
        f"-> >= {gatt_writes * 0.05 + outer_sends * interval:.1f} s (+1 round trip per write-with-response)"
    )
    print(f"  serial before: {outer_sends} writes x {model.interval_ms} ms -> >= {outer_sends * interval:.2f} s")
    print(f"  serial and BLE now: {len(writes)} writes x {model.interval_ms} ms -> >= {len(writes) * interval:.2f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
