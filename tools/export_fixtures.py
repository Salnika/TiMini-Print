#!/usr/bin/env python3
"""Export test vectors for the TypeScript port (mobile/src/protocol, mobile/src/render).

The Jest tests decode these cases and must produce byte-identical packets, lines,
jobs, write chunks and printer messages, and the same receipt markup parsing and task
card markup. Inputs are synthetic and deterministic (no fonts, seeded randomness), so
the files are the same on every OS.

    python3 tools/export_fixtures.py           # rewrite the fixture file
    python3 tools/export_fixtures.py --check   # exit 1 when it is out of date
"""
from __future__ import annotations

import argparse
import base64
import json
import random
import sys
import warnings
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from timiniprint.app.task import DEFAULT_NOTES_HEIGHT_MM, build_task_markup  # noqa: E402
from timiniprint.devices import PrinterModelRegistry  # noqa: E402
from timiniprint.protocol import build_job, iter_job  # noqa: E402
from timiniprint.protocol.commands import (  # noqa: E402
    blackening_cmd,
    crc8_value,
    dev_state_cmd,
    energy_cmd,
    feed_paper_cmd,
    make_packet,
    paper_cmd,
    print_mode_cmd,
    retract_paper_cmd,
)
from timiniprint.protocol.encoding import pack_line, rle_encode_line  # noqa: E402
from timiniprint.protocol.responses import DEV_STATE_CMD, PrinterMessageParser, count_commands  # noqa: E402
from timiniprint.rendering.converters.receipt import parse_receipt_line  # noqa: E402
from timiniprint.transport.flow import iter_transfer_chunks  # noqa: E402

FIXTURE_PATH = ROOT_DIR / "mobile" / "src" / "protocol" / "__tests__" / "fixtures" / "protocol.json"
RENDER_FIXTURE_PATH = ROOT_DIR / "mobile" / "src" / "render" / "__tests__" / "fixtures" / "markup.json"
X6H_WIDTH = 384

# Job parameters: the X6h profile for text, the settings calibrated on the printer, and
# every other branch of the encoder (image mode, no energy, raw lines, MSB, new format).
X6H_TEXT = dict(
    is_text=True,
    speed=10,
    energy=8000,
    blackening=3,
    compress=True,
    lsb_first=True,
    new_format=False,
    feed_padding=0,
    dev_dpi=200,
)
CALIBRATED = dict(X6H_TEXT, speed=1, energy=3000, blackening=5)
OTHER_BRANCHES = dict(
    is_text=False,
    speed=20,
    energy=0,
    blackening=9,
    compress=False,
    lsb_first=False,
    new_format=True,
    feed_padding=12,
    dev_dpi=300,
)

Pixels = List[int]

# Every branch of the receipt markup: the Python test cases, the example receipt and edge cases.
MARKUP_LINES = [
    "# Café du Coin",
    "^ 12 rue de la Paix",
    "> Ticket 123",
    "2 x Café | 3,00 €",
    "A | B | 1,00",
    "**TOTAL | 25,00 €**",
    "^ **Merci**",
    "---",
    "  -------  ",
    "===",
    "--",
    "-=-",
    "   ",
    "",
    "\\# pas un titre | ni des colonnes",
    "\\",
    "  \\pas échappé",
    "#hashtag",
    "  indenté",
    "[box]",
    "[BOX 12]",
    "[box  7]",
    "[box 7 ]",
    "[box 0]",
    "[space]",
    "[space 10]",
    "[space 0]",
    "Échéance : ___",
    "Due:___",
    "______",
    "__",
    "\\[box]",
    "# Titre ___",
    "^ Merci ___",
    "> a | b",
    "a |",
    "| b",
    "****",
    "**ab**",
    "** gras **",
    "^ ",
    "# ",
    "^ centré  ",
    "Réunion | budget",
    "21/10/2026 14:32 | Ticket n°000123",
    "\ttabulation",
]

# Task cards: the Python test cases plus a description with CRLF and a due date given.
TASKS = [
    dict(title="  Appeler\nle   plombier ", created=datetime(2026, 10, 21, 18, 2)),
    dict(
        title="Plombier",
        created=datetime(2026, 10, 23, 9, 0),
        description="  # pas un titre\n\nPrix : 12 | 15 €\nSignature ___  ",
    ),
    dict(title="A", created=datetime(2026, 10, 23, 9, 0), description="  \n "),
    dict(title="Courses", created=datetime(2026, 1, 2, 3, 4), due="25/10", notes_height_mm=50),
    dict(
        title="Réunion | budget",
        created=datetime(2026, 12, 31, 23, 59),
        due="vendredi 14h",
        description="Ligne 1\r\nLigne 2\n",
    ),
]


def build_render_fixtures() -> Dict[str, object]:
    return {
        "generator": "tools/export_fixtures.py",
        "markup": [{"raw": raw, **asdict(parse_receipt_line(raw))} for raw in MARKUP_LINES],
        "tasks": [_task_case(task) for task in TASKS],
    }


def _task_case(task: Dict[str, object]) -> Dict[str, object]:
    options = {key: value for key, value in task.items() if key not in ("title", "created")}
    return {
        "title": task["title"],
        "created": task["created"].strftime("%Y-%m-%dT%H:%M"),
        "due": task.get("due"),
        "notes_height_mm": task.get("notes_height_mm", DEFAULT_NOTES_HEIGHT_MM),
        "description": task.get("description"),
        "markup": build_task_markup(task["title"], task["created"], **options),
    }


def build_fixtures() -> Dict[str, object]:
    return {
        "generator": "tools/export_fixtures.py",
        "crc8": _crc_cases(),
        "commands": _command_cases(),
        "lines": _line_cases(),
        "jobs": _job_cases(),
        "chunks": _chunk_cases(),
        "messages": _message_cases(),
        "profile": _x6h_profile(),
    }


def _crc_cases() -> List[Dict[str, object]]:
    payloads = [b"", b"\x00", b"\x10", b"\x01\x02\x03", b"TiMini", bytes(range(256))]
    return [{"data": data.hex(), "crc": crc8_value(data)} for data in payloads]


def _command_cases() -> List[Dict[str, object]]:
    cases: List[Dict[str, object]] = []

    def add(name: str, packet: bytes, new_format: bool, value: Optional[int] = None, **extra: object) -> None:
        cases.append({"name": name, "value": value, "new_format": new_format, "packet": packet.hex(), **extra})

    for nf in (False, True):
        for cmd, payload in ((0xA1, b"\x01\x02\x03"), (0xA3, b""), (0xA2, bytes(range(256)) + bytes(44))):
            add("packet", make_packet(cmd, payload, nf), nf, cmd=cmd, payload=payload.hex())
        for level in (-1, 1, 3, 5, 9):
            add("blackening", blackening_cmd(level, nf), nf, level)
        for energy in (0, 3000, 8000, 65535):
            add("energy", energy_cmd(energy, nf), nf, energy)
        for is_text in (0, 1):
            add("print_mode", print_mode_cmd(bool(is_text), nf), nf, is_text)
        for speed in (0, 1, 10, 300):
            add("speed", feed_paper_cmd(speed, nf), nf, speed)
        for dpi in (200, 300):
            add("paper", paper_cmd(dpi, nf), nf, dpi)
            add("retract", retract_paper_cmd(dpi, nf), nf, dpi)
        add("device_state", dev_state_cmd(nf), nf)
    return cases


def _line_cases() -> List[Dict[str, object]]:
    rng = random.Random(7)
    lines = {
        "white": [0] * X6H_WIDTH,
        "black": [1] * X6H_WIDTH,
        "single_dot": [1] + [0] * (X6H_WIDTH - 1),
        "long_runs": [0] * 127 + [1] * 129 + [0] * 128,
        "alternating": [0, 1] * (X6H_WIDTH // 2),
        "random": [rng.randint(0, 1) for _ in range(X6H_WIDTH)],
        "partial_byte": [1, 0, 1, 0, 1, 1, 0, 0, 1, 1],
    }
    return [
        {
            "name": name,
            "bits": "".join(str(pixel) for pixel in line),
            "rle": bytes(rle_encode_line(line)).hex(),
            "packed_lsb": pack_line(line, True).hex(),
            "packed_msb": pack_line(line, False).hex(),
        }
        for name, line in lines.items()
    ]


def _job_cases() -> List[Dict[str, object]]:
    rasters = [
        ("checker_16x3", 16, _checker(16, 3), OTHER_BRANCHES),
        ("rows_384", X6H_WIDTH, _sample_rows(), X6H_TEXT),
        ("tall_450", X6H_WIDTH, _tall_pattern(450), X6H_TEXT),
        ("task_card_384", X6H_WIDTH, _task_card(), CALIBRATED),
    ]
    cases = []
    for name, width, pixels, params in rasters:
        job = build_job(pixels, width, **params)
        cases.append(
            {
                "name": name,
                "width": width,
                "height": len(pixels) // width,
                "raster": base64.b64encode(_pack_rows(pixels, width)).decode("ascii"),
                **params,
                "packet_count": sum(1 for _ in iter_job(pixels, width, **params)),
                "state_queries": count_commands(job, DEV_STATE_CMD),
                "job": base64.b64encode(job).decode("ascii"),
            }
        )
    return cases


def _chunk_cases() -> List[Dict[str, object]]:
    packets = [bytes.fromhex(item) for item in ("0102", "030405", "", "06", "0708090a0b")]
    job_packets = list(iter_job(_task_card(), X6H_WIDTH, **CALIBRATED))
    cases = []
    for name, items, size in (("small", packets, 4), ("one_byte", packets, 1), ("task_card_180", job_packets, 180)):
        chunks = list(iter_transfer_chunks(items, size))
        cases.append(
            {
                "name": name,
                "size": size,
                "packets": [base64.b64encode(item).decode("ascii") for item in items],
                "chunks": [base64.b64encode(chunk).decode("ascii") for chunk in chunks],
            }
        )
    return cases


def _message_cases() -> List[Dict[str, object]]:
    pause = "5178ae0101001070ff"
    resume = "5178ae0101000000ff"
    state = "5178a3010300000e2800ff"
    noise = "0012" + pause[:-2] + "00" + "5178ae01ffff" + "5199"
    streams = (
        ("flow_control", pause + resume, [9, 9]),
        ("state_reply_split", state, [1, 4, 3, 3]),
        ("noise_then_resume", noise + resume, [64]),
        ("pause_split_across_reads", pause + resume, [1, 4, 7, 6]),
    )
    cases = []
    for name, stream, feeds in streams:
        data = bytes.fromhex(stream)
        parser = PrinterMessageParser()
        messages = []
        offset = 0
        for size in feeds:
            messages.extend(parser.feed(data[offset : offset + size]))
            offset += size
        messages.extend(parser.feed(data[offset:]))
        cases.append(
            {
                "name": name,
                "stream": stream,
                "feeds": feeds,
                "messages": [
                    {"cmd": message.cmd, "payload": message.payload.hex(), "flow_paused": message.flow_paused}
                    for message in messages
                ],
            }
        )
    return cases


def _x6h_profile() -> Dict[str, object]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        model = PrinterModelRegistry.load().get("X6h")
    return {
        "model": model.model_no,
        "width": model.width,
        "dpi": model.dev_dpi,
        "text_speed": model.text_print_speed,
        "image_speed": model.img_print_speed,
        "text_energy": model.text_energy,
        "image_energy": model.moderation_energy,
        "compress": model.new_compress,
        "lsb_first": not model.a4xii,
        "new_format": model.new_format,
        "chunk_size": model.img_mtu,
        "chunk_interval_ms": model.interval_ms,
    }


def _checker(width: int, height: int) -> Pixels:
    return [(x + y) % 2 for y in range(height) for x in range(width)]


def _sample_rows() -> Pixels:
    rows = [line["bits"] for line in _line_cases() if len(line["bits"]) == X6H_WIDTH]
    return [int(bit) for row in rows for bit in row]


def _tall_pattern(height: int) -> Pixels:
    rows: List[Pixels] = []
    for y in range(height):
        row = [0] * X6H_WIDTH
        if y % 5 == 0:
            start = (y * 7) % 300
            row[start : start + 40] = [1] * 40
        rows.append(row)
    return [pixel for row in rows for pixel in row]


def _task_card() -> Pixels:
    """A 384 px card shaped like a task card: blocks of pseudo text, rules, a frame."""
    rng = random.Random(42)
    height = 480
    rows = [[0] * X6H_WIDTH for _ in range(height)]

    def fill(x0: int, y0: int, x1: int, y1: int) -> None:
        for y in range(max(0, y0), min(height, y1)):
            rows[y][max(0, x0) : min(X6H_WIDTH, x1)] = [1] * (min(X6H_WIDTH, x1) - max(0, x0))

    def text_line(y: int, glyph_height: int, x: int, end: int) -> None:
        while x < end:
            glyph = rng.randint(4, 14)
            fill(x, y, x + glyph, y + glyph_height)
            x += glyph + rng.randint(2, 9)

    text_line(4, 14, 200, 380)
    text_line(26, 34, 30, 350)
    fill(0, 70, X6H_WIDTH, 72)
    for y in (80, 102, 124):
        text_line(y, 16, 0, 370)
    text_line(170, 16, 0, 100)
    fill(110, 186, X6H_WIDTH, 188)
    text_line(200, 16, 0, 70)
    fill(0, 222, X6H_WIDTH, 224)
    fill(0, 222, 2, 440)
    fill(X6H_WIDTH - 2, 222, X6H_WIDTH, 440)
    fill(0, 438, X6H_WIDTH, 440)
    return [pixel for row in rows for pixel in row]


def _pack_rows(pixels: Pixels, width: int) -> bytes:
    """Rows packed 8 pixels per byte, most significant bit first, 1 = black."""
    return b"".join(pack_line(pixels[y * width : (y + 1) * width], False) for y in range(len(pixels) // width))


def fixture_files() -> Dict[Path, str]:
    """Each fixture file and the content it must have."""
    return {
        FIXTURE_PATH: _to_json(build_fixtures()),
        RENDER_FIXTURE_PATH: _to_json(build_render_fixtures()),
    }


def _to_json(data: Dict[str, object]) -> str:
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="Fail when a fixture file is out of date")
    args = parser.parse_args()
    files = fixture_files()
    if args.check:
        stale = [path for path, content in files.items() if not path.exists() or path.read_text(encoding="utf-8") != content]
        for path in stale:
            print(f"{path} is out of date: run python3 tools/export_fixtures.py", file=sys.stderr)
        if stale:
            return 1
        print("fixtures up to date")
        return 0
    for path, content in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        print(f"wrote {path.relative_to(ROOT_DIR)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
