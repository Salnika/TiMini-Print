from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional

from ..devices import DeviceResolver, PrinterModel, PrinterModelRegistry
from ..protocol.responses import DEV_STATE_CMD, PrinterMessage, count_commands
from ..transport.bluetooth import SppBackend
from ..transport.bluetooth.constants import IS_MACOS
from ..transport.bluetooth.types import DeviceTransport
from ..transport.flow import END_OF_JOB_TIMEOUT_S
from ..transport.serial import DEFAULT_SERIAL_OPEN_DELAY_MS, SERIAL_BAUD_RATE, SerialTransport
from .config import (
    CONFIG_KEYS,
    DEFAULT_IDLE_TIMEOUT_S,
    DEFAULT_SERVER_PORT,
    PRINT_OPTION_KEYS,
    default_config_path,
    load_config,
    save_config,
)
from .diagnostics import emit_startup_warnings
from .server import (
    SUFFIX_CONTENT_TYPES,
    BluetoothLink,
    PrintRequest,
    PrintServerClient,
    PrintService,
    SerialLink,
    run_server,
)
from .task import DEFAULT_NOTES_HEIGHT_MM, build_task_markup
from .. import reporting

DEFAULT_TRANSFER_CHUNK_SIZE = 180
DEFAULT_TRANSFER_INTERVAL_MS = 4
MIN_SERIAL_BAUD = 1200
MAX_SERIAL_BAUD = 3000000
MIN_SERIAL_CHUNK_SIZE = 1
MAX_SERIAL_CHUNK_SIZE = 65535
MIN_SERIAL_INTERVAL_MS = 0
MAX_SERIAL_INTERVAL_MS = 60000
MIN_SERIAL_OPEN_DELAY_MS = 0
MAX_SERIAL_OPEN_DELAY_MS = 60000
MIN_FEED_PADDING = 0
MAX_FEED_PADDING = 255
MIN_SERVER_PORT = 1
MAX_SERVER_PORT = 65535
MIN_PRINT_SPEED = 1
MAX_PRINT_SPEED = 255
MIN_ENERGY = 1
MAX_ENERGY = 65535
MIN_NOTES_HEIGHT_MM = 5
MAX_NOTES_HEIGHT_MM = 300
TRANSPORT_CHOICES = ("serial", "bluetooth")
STDIN_FILE_SIGNATURES = (
    (b"%PDF-", ".pdf"),
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"GIF87a", ".gif"),
    (b"GIF89a", ".gif"),
)


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    """Parse the command line; values from the config file are used as defaults."""
    parser = build_parser()
    known, _ = parser.parse_known_args(argv)
    config_path = Path(known.config).expanduser() if known.config else default_config_path()
    given_transports = [key for key in TRANSPORT_CHOICES if getattr(known, key)]
    parser.set_defaults(**_drop_replaced_transport(load_config(config_path), given_transports))
    args = parser.parse_args(argv)
    args.config_path = config_path
    return args


def _drop_replaced_transport(values: Dict[str, Any], given: Iterable[str]) -> Dict[str, Any]:
    """An explicit --serial or --bluetooth replaces the other one from the config."""
    replaced = set(TRANSPORT_CHOICES) - set(given) if given else set()
    return {key: value for key, value in values.items() if key not in replaced}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="TiMini Print: Bluetooth printing for TiMini-compatible thermal printers."
    )
    parser.add_argument("path", nargs="?", help="File to print (.png/.jpg/.pdf/.txt), or - to read it from standard input")
    parser.add_argument("--bluetooth", help="Bluetooth name or address (default: first supported printer)")
    parser.add_argument("--serial", metavar="PATH", help="Serial port path to bypass Bluetooth (e.g. /dev/rfcomm0)")
    parser.add_argument("--baud", type=int, metavar="N", help=f"Serial baud rate for --serial (default: {SERIAL_BAUD_RATE})")
    parser.add_argument("--chunk-size", type=int, metavar="N", help="Serial chunk size override for --serial (default: model img_mtu)")
    parser.add_argument("--interval-ms", type=int, metavar="N", help="Serial inter-chunk delay in ms for --serial (default: model interval_ms)")
    parser.add_argument("--serial-open-delay-ms", type=int, metavar="N", help=f"Delay after opening --serial before writing (default: {DEFAULT_SERIAL_OPEN_DELAY_MS})")
    parser.add_argument("--rtscts", action="store_true", help="Enable RTS/CTS flow control for --serial")
    parser.add_argument("--xonxoff", action="store_true", help="Enable XON/XOFF flow control for --serial")
    parser.add_argument("--dsrdtr", action="store_true", help="Enable DSR/DTR flow control for --serial")
    parser.add_argument("--model", help="Printer model number (required for --serial)")
    parser.add_argument("--scan", action="store_true", help="List nearby supported printers and exit")
    parser.add_argument("--list-models", action="store_true", help="List known printer models and exit")
    parser.add_argument("--debug", action="store_true", help="Print debug diagnostics in CLI mode")
    parser.add_argument("--text", metavar="TEXT", help="Print raw text instead of a file path")
    parser.add_argument("--text-font", metavar="PATH", help="Path to a .ttf/.otf font used for text rendering (default: monospace bold)")
    parser.add_argument("--text-columns", type=int, metavar="N", help="Target number of characters per line for text rendering")
    parser.add_argument("--text-hard-wrap", action="store_true", help="Disable whitespace word wrapping (enable hard-wrap by width) for text rendering (.txt or --text)")
    parser.add_argument("--receipt", action="store_true", help="Lay out text as a receipt: '# Title', '^ centered', '> right', 'Label | 3,00', '**bold**', '---' rule; bold sans-serif font (Helvetica Bold on macOS) and compact lines")
    parser.add_argument("--line-spacing", type=int, metavar="PX", help="Pixels between receipt lines with --receipt (default: 2)")
    parser.add_argument("--preview", metavar="PNG", help="Save the page as it would print to a PNG file instead of printing")
    parser.add_argument("--task", metavar="NAME", help="Print a task card: creation date, NAME, a due date to fill in and a notes box")
    parser.add_argument("-d", "--description", metavar="TEXT", help="With --task: description printed under the task name (- reads it from standard input)")
    parser.add_argument("--due", metavar="TEXT", help="With --task: due date to print instead of a line to fill in")
    parser.add_argument("--notes-height", type=int, metavar="MM", help=f"With --task: height of the notes box in mm (default: {DEFAULT_NOTES_HEIGHT_MM})")
    parser.add_argument("--pdf-pages", metavar="PAGES", help="PDF pages to print (e.g. 1,3-5). Default: all pages")
    parser.add_argument("--pdf-page-gap", type=int, metavar="MM", help="Extra vertical gap between PDF pages in millimeters (default: 0)")
    parser.add_argument("--feed-padding", type=int, metavar="N", help="Extra feed padding at end of each page/job (default: 0)")
    parser.add_argument("--no-trim-side-margins", action="store_false", dest="trim_side_margins", help="Disable auto-trimming white side margins for images and PDFs")
    parser.add_argument("--no-trim-top-bottom-margins", action="store_false", dest="trim_top_bottom_margins", help="Disable auto-trimming white top/bottom margins for images and PDFs")
    parser.add_argument("--darkness", type=int, choices=range(1, 6), help="Print darkness (1-5)")
    parser.add_argument("--print-speed", type=int, metavar="N", help="Speed value sent to the printer, 1-255 (default: the model's, 10 for X6h)")
    parser.add_argument("--energy", type=int, metavar="N", help="Heating energy sent to the printer, 1-65535 (default: the model's, 8000 for X6h text)")
    parser.set_defaults(trim_side_margins=True)
    parser.set_defaults(trim_top_bottom_margins=True)
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--force-text-mode", action="store_true", help="Force printer protocol text mode")
    mode_group.add_argument("--force-image-mode", action="store_true", help="Force printer protocol image mode")
    motion_group = parser.add_mutually_exclusive_group()
    motion_group.add_argument("--feed", action="store_true", help="Advance paper")
    motion_group.add_argument("--retract", action="store_true", help="Retract paper")
    parser.add_argument("--config", metavar="PATH", help=f"JSON file whose values are used as option defaults (default: {default_config_path()})")
    parser.add_argument("--setup", action="store_true", help="Detect the printer and save it to the config file, with the options given on the command line")
    parser.add_argument("--serve", action="store_true", help="Run a local print server that keeps the printer connection open between jobs")
    parser.add_argument("--server-port", type=int, metavar="N", help=f"Local port of the print server (default: {DEFAULT_SERVER_PORT})")
    parser.add_argument("--idle-timeout", type=int, metavar="SECONDS", help=f"With --serve, close the printer connection after this idle time, 0 = never (default: {DEFAULT_IDLE_TIMEOUT_S})")
    parser.add_argument("--no-server", action="store_true", help="Print directly even when a print server is running")
    parser.epilog = (
        "If any CLI options/arguments are provided, the GUI will not be launched. "
        "Print jobs go through the print server (--serve) when one is running for the same printer."
    )
    return parser


def list_models() -> int:
    registry = PrinterModelRegistry.load()
    for model in registry.models:
        print(model.model_no)
    return 0


def scan_devices(reporter: reporting.Reporter) -> int:
    async def run() -> None:
        registry = PrinterModelRegistry.load()
        resolver = DeviceResolver(registry)
        devices, failures = await SppBackend.scan_with_failures(
            include_classic=True,
            include_ble=True,
        )
        devices = resolver.filter_printer_devices(devices)
        for failure in failures:
            if failure.transport == DeviceTransport.BLE:
                reporter.warning(reporting.WARNING_SCAN_BLE_FAILED, detail=str(failure.error))
            else:
                reporter.warning(reporting.WARNING_SCAN_CLASSIC_FAILED, detail=str(failure.error))
        for device in devices:
            name = device.name or ""
            transport_label = f" [{device.transport.value}]"
            status = " [unpaired]" if device.paired is False else ""
            if name:
                print(f"{name} ({device.address}){transport_label}{status}")
            else:
                print(f"{device.address}{transport_label}{status}")

    try:
        asyncio.run(run())
    except Exception as exc:
        reporter.error(reporting.ERROR_SCAN_FAILED, detail=str(exc), exc=exc)
        return 2
    return 0


def launch_gui() -> int:
    from .gui import TiMiniPrintGUI

    app = TiMiniPrintGUI()
    app.mainloop()
    return 0


def _tkinter_missing_message() -> str:
    message = "Tk support is missing in this Python runtime (_tkinter not found), so GUI mode cannot start."
    if sys.platform == "darwin":
        message += (
            f" On macOS with Homebrew Python {sys.version_info.major}.{sys.version_info.minor}, "
            f"install Tk with: brew install python-tk@{sys.version_info.major}.{sys.version_info.minor}"
        )
    message += " Use CLI mode by passing arguments (run: python3 timiniprint.py --help)."
    return message


class _CountingStream:
    def __init__(self, chunks: Iterable[bytes]) -> None:
        self._iterator = iter(chunks)
        self.total_bytes = 0
        # End-of-job device state queries, each answered by the printer when it gets there.
        self.state_queries = 0

    def __iter__(self) -> "_CountingStream":
        return self

    def __next__(self) -> bytes:
        chunk = next(self._iterator)
        self.total_bytes += len(chunk)
        self.state_queries += count_commands(chunk, DEV_STATE_CMD)
        return chunk


def build_print_data(
    model: PrinterModel,
    path: Optional[str],
    text_mode: Optional[bool] = None,
    blackening: Optional[int] = None,
    text_input: Optional[str] = None,
    text_font: Optional[str] = None,
    text_columns: Optional[int] = None,
    text_wrap: bool = True,
    trim_side_margins: bool = True,
    trim_top_bottom_margins: bool = True,
    pdf_pages: Optional[str] = None,
    pdf_page_gap_mm: int = 5,
    feed_padding: Optional[int] = None,
    receipt: bool = False,
    line_spacing: Optional[int] = None,
    print_speed: Optional[int] = None,
    energy: Optional[int] = None,
) -> bytes:
    return b"".join(
        iter_print_data(
            model,
            path,
            text_mode,
            blackening,
            text_input,
            text_font,
            text_columns,
            text_wrap,
            trim_side_margins,
            trim_top_bottom_margins,
            pdf_pages,
            pdf_page_gap_mm,
            feed_padding,
            receipt,
            line_spacing,
            print_speed,
            energy,
        )
    )


def iter_print_data(
    model: PrinterModel,
    path: Optional[str],
    text_mode: Optional[bool] = None,
    blackening: Optional[int] = None,
    text_input: Optional[str] = None,
    text_font: Optional[str] = None,
    text_columns: Optional[int] = None,
    text_wrap: bool = True,
    trim_side_margins: bool = True,
    trim_top_bottom_margins: bool = True,
    pdf_pages: Optional[str] = None,
    pdf_page_gap_mm: int = 5,
    feed_padding: Optional[int] = None,
    receipt: bool = False,
    line_spacing: Optional[int] = None,
    print_speed: Optional[int] = None,
    energy: Optional[int] = None,
) -> Iterator[bytes]:
    builder = _make_job_builder(
        model,
        text_mode=text_mode,
        blackening=blackening,
        text_font=text_font,
        text_columns=text_columns,
        text_wrap=text_wrap,
        trim_side_margins=trim_side_margins,
        trim_top_bottom_margins=trim_top_bottom_margins,
        pdf_pages=pdf_pages,
        pdf_page_gap_mm=pdf_page_gap_mm,
        feed_padding=feed_padding,
        receipt=receipt,
        line_spacing=line_spacing,
        print_speed=print_speed,
        energy=energy,
    )
    if text_input is None:
        if not path:
            raise RuntimeError("Missing file path")
        return builder.iter_from_file(path)
    return _iter_text_input_data(builder, text_input)


def _make_job_builder(
    model: PrinterModel,
    *,
    text_mode: Optional[bool] = None,
    blackening: Optional[int] = None,
    text_font: Optional[str] = None,
    text_columns: Optional[int] = None,
    text_wrap: bool = True,
    trim_side_margins: bool = True,
    trim_top_bottom_margins: bool = True,
    pdf_pages: Optional[str] = None,
    pdf_page_gap_mm: int = 5,
    feed_padding: Optional[int] = None,
    receipt: bool = False,
    line_spacing: Optional[int] = None,
    print_speed: Optional[int] = None,
    energy: Optional[int] = None,
):
    from ..printing import PrintJobBuilder, PrintSettings

    settings = PrintSettings(
        text_mode=text_mode,
        text_font=text_font,
        text_columns=text_columns,
        text_wrap=text_wrap,
        trim_side_margins=trim_side_margins,
        trim_top_bottom_margins=trim_top_bottom_margins,
        pdf_pages=pdf_pages,
        pdf_page_gap_mm=pdf_page_gap_mm,
        receipt=receipt,
        line_spacing=line_spacing,
        print_speed=print_speed,
        energy=energy,
    )
    if blackening is not None:
        settings.blackening = blackening
    if feed_padding is not None:
        settings.feed_padding = _validate_int_range(
            "Feed padding",
            feed_padding,
            MIN_FEED_PADDING,
            MAX_FEED_PADDING,
        )
    return PrintJobBuilder(model, settings)


def _iter_text_input_data(builder, text_input: str) -> Iterator[bytes]:
    with _text_input_file(text_input) as path:
        yield from builder.iter_from_file(path)


@contextlib.contextmanager
def _text_input_file(text_input: str) -> Iterator[str]:
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as handle:
            handle.write(text_input)
            temp_path = handle.name
        yield temp_path
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


def _print_options_for_args(args: argparse.Namespace) -> Dict[str, Any]:
    return {
        "text_mode": _resolve_text_mode(args),
        "blackening": _resolve_blackening(args),
        "text_font": _resolve_text_font(args),
        "text_columns": _resolve_text_columns(args),
        "text_wrap": _resolve_text_wrap(args),
        "trim_side_margins": _resolve_trim_side_margins(args),
        "trim_top_bottom_margins": _resolve_trim_top_bottom_margins(args),
        "pdf_pages": _resolve_pdf_pages(args),
        "pdf_page_gap_mm": _resolve_pdf_page_gap(args),
        "feed_padding": _resolve_feed_padding(args),
        "receipt": bool(args.receipt),
        "line_spacing": _resolve_line_spacing(args),
        "print_speed": _resolve_optional_range(args.print_speed, "Print speed", MIN_PRINT_SPEED, MAX_PRINT_SPEED),
        "energy": _resolve_optional_range(args.energy, "Energy", MIN_ENERGY, MAX_ENERGY),
    }


def _resolve_optional_range(value: Optional[int], label: str, min_value: int, max_value: int) -> Optional[int]:
    if value is None:
        return None
    return _validate_int_range(label, value, min_value, max_value)


def _iter_print_data_for_args(model: PrinterModel, args: argparse.Namespace) -> Iterator[bytes]:
    return iter_print_data(model, args.path, text_input=_resolve_text_input(args), **_print_options_for_args(args))


def save_preview(args: argparse.Namespace) -> int:
    from PIL import Image

    if not args.model:
        raise RuntimeError("--preview needs the printer model for the paper width: pass --model or run --setup")
    model = DeviceResolver(PrinterModelRegistry.load()).require_model(args.model)
    builder = _make_job_builder(model, **_print_options_for_args(args))
    if args.text is not None:
        with _text_input_file(args.text) as path:
            pages = builder.render_pages(path)
    else:
        pages = builder.render_pages(args.path)
    sheet = Image.new("1", (pages[0].width, sum(page.height for page in pages)), 1)
    y = 0
    for page in pages:
        sheet.paste(page, (0, y))
        y += page.height
    sheet.save(args.preview)
    length_mm = sheet.height * 25.4 / model.dev_dpi
    print(f"Saved {args.preview} ({sheet.width}x{sheet.height} px, {length_mm:.0f} mm of paper)")
    return 0


def _apply_task(args: argparse.Namespace) -> None:
    """Turn --task into receipt text, so it prints, previews or goes to the server like --text."""
    if args.task is None:
        if args.description is not None or args.due is not None or args.notes_height is not None:
            raise ValueError("--description, --due and --notes-height require --task")
        return
    if args.path or args.text is not None:
        raise ValueError("Provide either --task, a file path or --text, not several. Use --help for usage.")
    if not args.task.strip():
        raise ValueError("--task needs a task name")
    notes_height = DEFAULT_NOTES_HEIGHT_MM
    if args.notes_height is not None:
        notes_height = _validate_int_range("Notes height", args.notes_height, MIN_NOTES_HEIGHT_MM, MAX_NOTES_HEIGHT_MM)
    description = args.description
    if description == "-":
        description = sys.stdin.read()
    args.text = build_task_markup(args.task, datetime.now(), args.due, notes_height, description)
    args.receipt = True


def _read_stdin_job(args: argparse.Namespace) -> Optional[str]:
    """Replace the "-" path: text goes to --text, a PDF or image to a temporary file (returned)."""
    data = sys.stdin.buffer.read()
    if not data:
        raise ValueError("Nothing to print on standard input")
    suffix = next((suffix for magic, suffix in STDIN_FILE_SIGNATURES if data.startswith(magic)), None)
    if suffix is None:
        args.path = None
        args.text = data.decode("utf-8-sig", errors="replace")
        return None
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
        handle.write(data)
    args.path = handle.name
    return handle.name


def build_paper_motion_data(model: PrinterModel, action: str) -> bytes:
    from ..protocol import advance_paper_cmd, retract_paper_cmd

    if action == "feed":
        return advance_paper_cmd(model.dev_dpi, model.new_format)
    if action == "retract":
        return retract_paper_cmd(model.dev_dpi, model.new_format)
    raise ValueError(f"Unknown paper motion action: {action}")


def _resolve_text_mode(args: argparse.Namespace) -> Optional[bool]:
    if args.force_text_mode:
        return True
    if args.force_image_mode:
        return False
    return None


def _resolve_blackening(args: argparse.Namespace) -> Optional[int]:
    return args.darkness


def _resolve_text_input(args: argparse.Namespace) -> Optional[str]:
    if args.text is None:
        return None
    return args.text


def _resolve_text_font(args: argparse.Namespace) -> Optional[str]:
    if args.text_font:
        return args.text_font
    return None


def _resolve_text_columns(args: argparse.Namespace) -> Optional[int]:
    if args.text_columns is None:
        return None
    if args.text_columns < 1:
        raise ValueError("Text columns must be at least 1")
    return args.text_columns


def _resolve_text_wrap(args: argparse.Namespace) -> bool:
    return not args.text_hard_wrap


def _resolve_pdf_pages(args: argparse.Namespace) -> Optional[str]:
    if not args.pdf_pages:
        return None
    return args.pdf_pages


def _resolve_line_spacing(args: argparse.Namespace) -> Optional[int]:
    if args.line_spacing is None:
        return None
    if args.line_spacing < 0:
        raise ValueError("Line spacing must be >= 0 pixels")
    return args.line_spacing


def _resolve_pdf_page_gap(args: argparse.Namespace) -> int:
    if args.pdf_page_gap is None:
        return 0
    if args.pdf_page_gap < 0:
        raise ValueError("PDF page gap must be >= 0 mm")
    return args.pdf_page_gap


def _resolve_feed_padding(args: argparse.Namespace) -> int:
    if args.feed_padding is None:
        return 0
    return _validate_int_range("Feed padding", args.feed_padding, MIN_FEED_PADDING, MAX_FEED_PADDING)


def _resolve_trim_side_margins(args: argparse.Namespace) -> bool:
    return bool(args.trim_side_margins)


def _resolve_trim_top_bottom_margins(args: argparse.Namespace) -> bool:
    return bool(args.trim_top_bottom_margins)


def _resolve_paper_motion_action(args: argparse.Namespace) -> Optional[str]:
    if args.feed:
        return "feed"
    if args.retract:
        return "retract"
    return None


def _validate_int_range(label: str, value: int, min_value: int, max_value: int) -> int:
    if value < min_value or value > max_value:
        raise ValueError(f"{label} must be between {min_value} and {max_value}")
    return value


def _validate_serial_options(args: argparse.Namespace) -> None:
    uses_serial_overrides = any(
        value is not None
        for value in (args.baud, args.chunk_size, args.interval_ms, args.serial_open_delay_ms)
    )
    if (uses_serial_overrides or args.rtscts or args.xonxoff or args.dsrdtr) and not args.serial:
        raise ValueError(
            "--baud, --chunk-size, --interval-ms, --serial-open-delay-ms, --rtscts, "
            "--xonxoff and --dsrdtr require --serial"
        )
    if args.baud is not None:
        _validate_int_range("Serial baud", args.baud, MIN_SERIAL_BAUD, MAX_SERIAL_BAUD)
    if args.chunk_size is not None:
        _validate_int_range(
            "Serial chunk size",
            args.chunk_size,
            MIN_SERIAL_CHUNK_SIZE,
            MAX_SERIAL_CHUNK_SIZE,
        )
    if args.interval_ms is not None:
        _validate_int_range(
            "Serial interval",
            args.interval_ms,
            MIN_SERIAL_INTERVAL_MS,
            MAX_SERIAL_INTERVAL_MS,
        )
    if args.serial_open_delay_ms is not None:
        _validate_int_range(
            "Serial open delay",
            args.serial_open_delay_ms,
            MIN_SERIAL_OPEN_DELAY_MS,
            MAX_SERIAL_OPEN_DELAY_MS,
        )
    if args.feed_padding is not None:
        _validate_int_range(
            "Feed padding",
            args.feed_padding,
            MIN_FEED_PADDING,
            MAX_FEED_PADDING,
        )


def _resolve_bluetooth_chunk_size(model: PrinterModel) -> int:
    return model.img_mtu or DEFAULT_TRANSFER_CHUNK_SIZE


def _resolve_bluetooth_interval_ms(model: PrinterModel) -> int:
    return model.interval_ms or DEFAULT_TRANSFER_INTERVAL_MS


def _resolve_serial_baud(args: argparse.Namespace) -> int:
    if args.baud is None:
        return SERIAL_BAUD_RATE
    return _validate_int_range("Serial baud", args.baud, MIN_SERIAL_BAUD, MAX_SERIAL_BAUD)


def _resolve_serial_chunk_size(args: argparse.Namespace, model: PrinterModel) -> int:
    if args.chunk_size is None:
        return model.img_mtu or DEFAULT_TRANSFER_CHUNK_SIZE
    return _validate_int_range(
        "Serial chunk size",
        args.chunk_size,
        MIN_SERIAL_CHUNK_SIZE,
        MAX_SERIAL_CHUNK_SIZE,
    )


def _resolve_serial_interval_ms(args: argparse.Namespace, model: PrinterModel) -> int:
    if args.interval_ms is None:
        return model.interval_ms or DEFAULT_TRANSFER_INTERVAL_MS
    return _validate_int_range(
        "Serial interval",
        args.interval_ms,
        MIN_SERIAL_INTERVAL_MS,
        MAX_SERIAL_INTERVAL_MS,
    )


def _resolve_serial_open_delay_ms(args: argparse.Namespace) -> int:
    if args.serial_open_delay_ms is None:
        return DEFAULT_SERIAL_OPEN_DELAY_MS
    return _validate_int_range(
        "Serial open delay",
        args.serial_open_delay_ms,
        MIN_SERIAL_OPEN_DELAY_MS,
        MAX_SERIAL_OPEN_DELAY_MS,
    )


def _debug_log(args: argparse.Namespace, message: str) -> None:
    if not args.debug:
        return
    print(f"[debug] {message}", file=sys.stderr)


def _printer_message_logger(args: argparse.Namespace) -> Optional[Callable[[PrinterMessage], None]]:
    if not args.debug:
        return None

    def log(message: PrinterMessage) -> None:
        payload = message.payload.hex(" ") or "-"
        _debug_log(args, f"printer message cmd=0x{message.cmd:02X} payload={payload}")

    return log


def _warn_alias_usage(match, device, reporter: reporting.Reporter) -> None:
    if not match.used_alias:
        return
    name = device.name or "unknown"
    address = device.address or "unknown"
    reporter.warning(
        reporting.WARNING_MODEL_ALIAS,
        detail=(
            "Detected printer via alias (name: "
            f"{name}, address: {address}). Using standard profile settings for "
            f"{match.model.model_no}. If you can, please help improve the model "
            "parameters and share details with the project."
        ),
    )


def print_bluetooth(
    args: argparse.Namespace,
    reporter: reporting.Reporter,
) -> int:
    registry = PrinterModelRegistry.load()
    resolver = DeviceResolver(registry)

    async def run() -> None:
        device = await resolver.resolve_printer_device(args.bluetooth, model_no=args.model)
        match = resolver.resolve_model_with_origin(device.name or "", args.model, device.address)
        _warn_alias_usage(match, device, reporter)
        model = match.model
        chunk_size = _resolve_bluetooth_chunk_size(model)
        interval_ms = _resolve_bluetooth_interval_ms(model)
        data_stream = _CountingStream(_iter_print_data_for_args(model, args))
        _debug_log(args, f"model={model.model_no}")
        _debug_log(args, f"transport=bluetooth/{device.transport.value} address={device.address}")
        _debug_log(
            args,
            f"chunk_size={chunk_size} interval_ms={interval_ms} baud=n/a payload_bytes=streaming",
        )
        backend = SppBackend(reporter=reporter, on_message=_printer_message_logger(args))
        await backend.connect(device, pairing_hint=device.paired is False)
        try:
            started = time.monotonic()
            await backend.write_iter(data_stream, chunk_size, interval_ms)
            sent = time.monotonic() - started
            # Writes without response may still be queued: wait for the printer to reach
            # the end of the job before disconnecting (and to time the print).
            replies = await backend.wait_for_messages(
                DEV_STATE_CMD, data_stream.state_queries, END_OF_JOB_TIMEOUT_S
            )
        finally:
            await backend.disconnect()
        _debug_log(args, f"payload_bytes_sent={data_stream.total_bytes}")
        if replies and len(replies) >= data_stream.state_queries:
            _debug_log(args, f"sent in {sent:.2f}s, printer done after {replies[-1].received_at - started:.2f}s")
        else:
            _debug_log(args, f"sent in {sent:.2f}s, no end-of-job reply from the printer")

    asyncio.run(run())
    return 0


def print_serial(args: argparse.Namespace) -> int:
    registry = PrinterModelRegistry.load()
    resolver = DeviceResolver(registry)
    model = resolver.require_model(args.model)
    baud_rate = _resolve_serial_baud(args)
    chunk_size = _resolve_serial_chunk_size(args, model)
    interval_ms = _resolve_serial_interval_ms(args, model)
    open_delay_ms = _resolve_serial_open_delay_ms(args)
    data_stream = _CountingStream(_iter_print_data_for_args(model, args))
    _debug_log(args, f"model={model.model_no}")
    _debug_log(args, f"transport=serial path={args.serial}")
    _debug_log(
        args,
        f"chunk_size={chunk_size} interval_ms={interval_ms} baud={baud_rate} "
        f"open_delay_ms={open_delay_ms} payload_bytes=streaming",
    )

    async def run() -> None:
        transport = SerialTransport(
            args.serial,
            baud_rate=baud_rate,
            rtscts=args.rtscts,
            xonxoff=args.xonxoff,
            dsrdtr=args.dsrdtr,
            open_delay_ms=open_delay_ms,
            on_message=_printer_message_logger(args),
        )
        await transport.write_iter(data_stream, chunk_size, interval_ms)

    asyncio.run(run())
    _debug_log(args, f"payload_bytes_sent={data_stream.total_bytes}")
    return 0


def paper_motion_bluetooth(
    args: argparse.Namespace,
    action: str,
    reporter: reporting.Reporter,
) -> int:
    registry = PrinterModelRegistry.load()
    resolver = DeviceResolver(registry)

    async def run() -> None:
        device = await resolver.resolve_printer_device(args.bluetooth, model_no=args.model)
        match = resolver.resolve_model_with_origin(device.name or "", args.model, device.address)
        _warn_alias_usage(match, device, reporter)
        model = match.model
        chunk_size = _resolve_bluetooth_chunk_size(model)
        interval_ms = _resolve_bluetooth_interval_ms(model)
        data = build_paper_motion_data(model, action)
        _debug_log(args, f"model={model.model_no}")
        _debug_log(args, f"transport=bluetooth/{device.transport.value} address={device.address}")
        _debug_log(
            args,
            f"chunk_size={chunk_size} interval_ms={interval_ms} baud=n/a payload_bytes={len(data)}",
        )
        backend = SppBackend(reporter=reporter, on_message=_printer_message_logger(args))
        await backend.connect(device, pairing_hint=device.paired is False)
        await backend.write(data, chunk_size, interval_ms)
        await backend.disconnect()

    asyncio.run(run())
    return 0


def paper_motion_serial(args: argparse.Namespace, action: str) -> int:
    registry = PrinterModelRegistry.load()
    resolver = DeviceResolver(registry)
    model = resolver.require_model(args.model)
    baud_rate = _resolve_serial_baud(args)
    chunk_size = _resolve_serial_chunk_size(args, model)
    interval_ms = _resolve_serial_interval_ms(args, model)
    open_delay_ms = _resolve_serial_open_delay_ms(args)
    data = build_paper_motion_data(model, action)
    _debug_log(args, f"model={model.model_no}")
    _debug_log(args, f"transport=serial path={args.serial}")
    _debug_log(
        args,
        f"chunk_size={chunk_size} interval_ms={interval_ms} baud={baud_rate} "
        f"open_delay_ms={open_delay_ms} payload_bytes={len(data)}",
    )

    async def run() -> None:
        transport = SerialTransport(
            args.serial,
            baud_rate=baud_rate,
            rtscts=args.rtscts,
            xonxoff=args.xonxoff,
            dsrdtr=args.dsrdtr,
            open_delay_ms=open_delay_ms,
            on_message=_printer_message_logger(args),
        )
        await transport.write(data, chunk_size, interval_ms)

    asyncio.run(run())
    return 0


def serve(args: argparse.Namespace, reporter: reporting.Reporter) -> int:
    if not args.model:
        raise RuntimeError("--serve needs the printer model: pass --model or run --setup first")
    registry = PrinterModelRegistry.load()
    resolver = DeviceResolver(registry)
    model = resolver.require_model(args.model)
    on_message = _printer_message_logger(args)
    if args.serial:
        transport = SerialTransport(
            args.serial,
            baud_rate=_resolve_serial_baud(args),
            rtscts=args.rtscts,
            xonxoff=args.xonxoff,
            dsrdtr=args.dsrdtr,
            open_delay_ms=_resolve_serial_open_delay_ms(args),
            on_message=on_message,
        )
        link = SerialLink(
            transport,
            _resolve_serial_chunk_size(args, model),
            _resolve_serial_interval_ms(args, model),
            f"{model.model_no} on {args.serial}",
        )
    else:
        link = BluetoothLink(
            SppBackend(reporter=reporter, on_message=on_message),
            lambda: resolver.resolve_printer_device(args.bluetooth, model_no=args.model),
            _resolve_bluetooth_chunk_size(model),
            _resolve_bluetooth_interval_ms(model),
            f"{model.model_no} over Bluetooth ({args.bluetooth or 'first printer found'})",
        )

    def render(request: PrintRequest, path: Optional[str]) -> Iterator[bytes]:
        if request.action != "print":
            return iter((build_paper_motion_data(model, request.action),))
        job_args = argparse.Namespace(**vars(args))
        for key, value in request.options.items():
            setattr(job_args, key, value)
        job_args.path = path
        job_args.text = None
        return _iter_print_data_for_args(model, job_args)

    service = PrintService(
        link,
        render,
        idle_timeout_s=_resolve_idle_timeout(args),
        log=_server_log,
        identity={"model": model.model_no, "serial": args.serial, "bluetooth": args.bluetooth},
    )
    return run_server(service, _resolve_server_port(args), _server_log)


def setup_config(args: argparse.Namespace, argv: List[str]) -> int:
    explicit = _explicit_config_options(argv)
    given_transports = [key for key in TRANSPORT_CHOICES if key in explicit]
    values = _drop_replaced_transport(load_config(args.config_path), given_transports)
    if not any(values.get(key) or explicit.get(key) for key in TRANSPORT_CHOICES):
        values.update(_detect_printer())
    values.update(explicit)
    if not values.get("model"):
        raise RuntimeError("Could not tell the printer model: pass --model (see --list-models)")
    save_config(args.config_path, values)
    print(f"Saved {args.config_path}")
    for key in sorted(values):
        print(f"  {key}: {values[key]}")
    return 0


def _explicit_config_options(argv: List[str]) -> Dict[str, Any]:
    parser = build_parser()
    defaults = vars(parser.parse_args([]))
    parsed = vars(parser.parse_args(argv))
    return {key: value for key, value in parsed.items() if key in CONFIG_KEYS and value != defaults[key]}


def _detect_printer() -> Dict[str, str]:
    """Find the printer: a serial port named after it, else Bluetooth.

    macOS creates /dev/cu.<name> ports for paired printers, but writes to them never
    reach the printer (no connection is opened), so only Bluetooth LE is tried there.
    """
    registry = PrinterModelRegistry.load()
    for port in [] if IS_MACOS else _list_serial_ports():
        name = os.path.basename(port)
        for prefix in ("cu.", "tty."):
            if name.startswith(prefix):
                name = name[len(prefix) :]
                break
        model = registry.detect_from_device_name(name)
        if model:
            return {"serial": port, "model": model.model_no}
    resolver = DeviceResolver(registry)
    device = asyncio.run(resolver.resolve_printer_device(None))
    model = resolver.resolve_model(device.name or "", None, device.address)
    return {"bluetooth": device.address, "model": model.model_no}


def _list_serial_ports() -> List[str]:
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return sorted(port.device for port in list_ports.comports())


def _print_via_server(args: argparse.Namespace, action: Optional[str]) -> Optional[int]:
    """Send the job to a running print server; None when there is none for this printer."""
    if args.no_server:
        return None
    client = PrintServerClient(_resolve_server_port(args))
    status = client.status()
    if status is None or not _server_matches(args, status):
        return None
    result = client.submit(_build_server_request(args, action))
    summary = f"print server ({status.get('link')}): {result.get('bytes')} bytes sent in {result.get('seconds')}s"
    if "printed_seconds" in result:
        summary += f", printer done after {result['printed_seconds']}s"
    _debug_log(args, summary)
    return 0


def _server_matches(args: argparse.Namespace, status: Dict[str, Any]) -> bool:
    for key in ("serial", "bluetooth", "model"):
        wanted = getattr(args, key)
        if wanted and wanted != status.get(key):
            return False
    return True


def _build_server_request(args: argparse.Namespace, action: Optional[str]) -> PrintRequest:
    if action:
        return PrintRequest(action=action)
    options = {key: getattr(args, key) for key in PRINT_OPTION_KEYS if getattr(args, key) is not None}
    if args.text is not None:
        return PrintRequest("print", ".txt", args.text.encode("utf-8"), options)
    suffix = os.path.splitext(args.path)[1].lower()
    if suffix not in SUFFIX_CONTENT_TYPES:
        raise ValueError("Supported formats: " + ", ".join(sorted(SUFFIX_CONTENT_TYPES)))
    if not os.path.isfile(args.path):
        raise FileNotFoundError(f"File not found: {args.path}")
    with open(args.path, "rb") as handle:
        return PrintRequest("print", suffix, handle.read(), options)


def _resolve_server_port(args: argparse.Namespace) -> int:
    if args.server_port is None:
        return DEFAULT_SERVER_PORT
    return _validate_int_range("Server port", args.server_port, MIN_SERVER_PORT, MAX_SERVER_PORT)


def _resolve_idle_timeout(args: argparse.Namespace) -> int:
    if args.idle_timeout is None:
        return DEFAULT_IDLE_TIMEOUT_S
    if args.idle_timeout < 0:
        raise ValueError("Idle timeout must be >= 0 seconds")
    return args.idle_timeout


def _server_log(message: str) -> None:
    print(f"[server] {message}", file=sys.stderr, flush=True)


def main(argv: Optional[List[str]] = None) -> int:
    reporter = reporting.Reporter([reporting.StderrSink()])
    emit_startup_warnings(reporter)
    if argv is None:
        argv = sys.argv[1:]
    if not argv:
        try:
            return launch_gui()
        except ModuleNotFoundError as exc:
            if exc.name == "_tkinter":
                reporter.error(detail=_tkinter_missing_message(), exc=exc)
                return 2
            raise
    try:
        args = parse_args(argv)
        _validate_serial_options(args)
    except ValueError as exc:
        reporter.error(detail=str(exc), exc=exc)
        return 2
    if args.list_models:
        return list_models()
    if args.scan:
        return scan_devices(reporter)
    if args.setup or args.serve:
        try:
            if args.setup:
                return setup_config(args, argv)
            return serve(args, reporter)
        except Exception as exc:
            reporter.error(detail=str(exc), exc=exc)
            return 2
    try:
        _apply_task(args)
    except ValueError as exc:
        reporter.error(detail=str(exc), exc=exc)
        return 2
    action = _resolve_paper_motion_action(args)
    if action and (args.path or args.text is not None):
        reporter.error(
            detail="Provide either --feed/--retract or a file path/--text, not both. Use --help for usage."
        )
        return 2
    if args.path and args.text is not None:
        reporter.error(detail="Provide either a file path or --text, not both. Use --help for usage.")
        return 2
    if not action and not args.path and args.text is None:
        reporter.error(detail="Missing file path, --text, or a paper motion option. Use --help for usage.")
        return 2
    if action and args.preview:
        reporter.error(detail="--preview needs a file path or --text, not --feed/--retract.")
        return 2
    stdin_file = None
    try:
        if args.path == "-":
            stdin_file = _read_stdin_job(args)
        if args.preview:
            return save_preview(args)
        server_result = _print_via_server(args, action)
        if server_result is not None:
            return server_result
        if action:
            if args.serial:
                return paper_motion_serial(args, action)
            return paper_motion_bluetooth(args, action, reporter)
        if args.serial:
            return print_serial(args)
        return print_bluetooth(args, reporter)
    except Exception as exc:
        reporter.error(detail=str(exc), exc=exc)
        return 2
    finally:
        if stdin_file and os.path.exists(stdin_file):
            os.remove(stdin_file)


if __name__ == "__main__":
    raise SystemExit(main())
