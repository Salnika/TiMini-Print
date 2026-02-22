from __future__ import annotations

import argparse
import asyncio
import os
import sys
import tempfile
from typing import Iterable, Iterator, Optional

from ..devices import DeviceResolver, PrinterModel, PrinterModelRegistry
from ..transport.bluetooth import SppBackend
from ..transport.bluetooth.types import DeviceTransport
from ..transport.serial import SERIAL_BAUD_RATE, SerialTransport
from .diagnostics import emit_startup_warnings
from .. import reporting

DEFAULT_TRANSFER_CHUNK_SIZE = 180
DEFAULT_TRANSFER_INTERVAL_MS = 4
MIN_SERIAL_BAUD = 1200
MAX_SERIAL_BAUD = 3000000
MIN_SERIAL_CHUNK_SIZE = 1
MAX_SERIAL_CHUNK_SIZE = 65535
MIN_SERIAL_INTERVAL_MS = 0
MAX_SERIAL_INTERVAL_MS = 60000
MIN_FEED_PADDING = 0
MAX_FEED_PADDING = 255


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="TiMini Print: Bluetooth printing for TiMini-compatible thermal printers."
    )
    parser.add_argument("path", nargs="?", help="File to print (.png/.jpg/.pdf/.txt)")
    parser.add_argument("--bluetooth", help="Bluetooth name or address (default: first supported printer)")
    parser.add_argument("--serial", metavar="PATH", help="Serial port path to bypass Bluetooth (e.g. /dev/rfcomm0)")
    parser.add_argument("--baud", type=int, metavar="N", help=f"Serial baud rate for --serial (default: {SERIAL_BAUD_RATE})")
    parser.add_argument("--chunk-size", type=int, metavar="N", help="Serial chunk size override for --serial (default: model img_mtu)")
    parser.add_argument("--interval-ms", type=int, metavar="N", help="Serial inter-chunk delay in ms for --serial (default: model interval_ms)")
    parser.add_argument("--model", help="Printer model number (required for --serial)")
    parser.add_argument("--scan", action="store_true", help="List nearby supported printers and exit")
    parser.add_argument("--list-models", action="store_true", help="List known printer models and exit")
    parser.add_argument("--debug", action="store_true", help="Print debug diagnostics in CLI mode")
    parser.add_argument("--text", metavar="TEXT", help="Print raw text instead of a file path")
    parser.add_argument("--text-font", metavar="PATH", help="Path to a .ttf/.otf font used for text rendering (default: monospace bold)")
    parser.add_argument("--text-columns", type=int, metavar="N", help="Target number of characters per line for text rendering")
    parser.add_argument("--text-hard-wrap", action="store_true", help="Disable whitespace word wrapping (enable hard-wrap by width) for text rendering (.txt or --text)")
    parser.add_argument("--pdf-pages", metavar="PAGES", help="PDF pages to print (e.g. 1,3-5). Default: all pages")
    parser.add_argument("--pdf-page-gap", type=int, metavar="MM", help="Extra vertical gap between PDF pages in millimeters (default: 0)")
    parser.add_argument("--feed-padding", type=int, metavar="N", help="Extra feed padding at end of each page/job (default: 0)")
    parser.add_argument("--no-trim-side-margins", action="store_false", dest="trim_side_margins", help="Disable auto-trimming white side margins for images and PDFs")
    parser.add_argument("--no-trim-top-bottom-margins", action="store_false", dest="trim_top_bottom_margins", help="Disable auto-trimming white top/bottom margins for images and PDFs")
    parser.add_argument("--darkness", type=int, choices=range(1, 6), help="Print darkness (1-5)")
    parser.set_defaults(trim_side_margins=True)
    parser.set_defaults(trim_top_bottom_margins=True)
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--force-text-mode", action="store_true", help="Force printer protocol text mode")
    mode_group.add_argument("--force-image-mode", action="store_true", help="Force printer protocol image mode")
    motion_group = parser.add_mutually_exclusive_group()
    motion_group.add_argument("--feed", action="store_true", help="Advance paper")
    motion_group.add_argument("--retract", action="store_true", help="Retract paper")
    parser.epilog = "If any CLI options/arguments are provided, the GUI will not be launched."
    return parser.parse_args()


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

    def __iter__(self) -> "_CountingStream":
        return self

    def __next__(self) -> bytes:
        chunk = next(self._iterator)
        self.total_bytes += len(chunk)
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
) -> Iterator[bytes]:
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
    builder = PrintJobBuilder(model, settings)
    if text_input is None:
        if not path:
            raise RuntimeError("Missing file path")
        return builder.iter_from_file(path)
    return _iter_text_input_data(builder, text_input)


def _iter_text_input_data(builder, text_input: str) -> Iterator[bytes]:
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".txt", encoding="utf-8", delete=False) as handle:
            handle.write(text_input)
            temp_path = handle.name
        yield from builder.iter_from_file(temp_path)
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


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
        value is not None for value in (args.baud, args.chunk_size, args.interval_ms)
    )
    if uses_serial_overrides and not args.serial:
        raise ValueError("--baud, --chunk-size and --interval-ms require --serial")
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


def _debug_log(args: argparse.Namespace, message: str) -> None:
    if not args.debug:
        return
    print(f"[debug] {message}", file=sys.stderr)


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
        device = await resolver.resolve_printer_device(args.bluetooth)
        match = resolver.resolve_model_with_origin(device.name or "", args.model, device.address)
        _warn_alias_usage(match, device, reporter)
        model = match.model
        chunk_size = _resolve_bluetooth_chunk_size(model)
        interval_ms = _resolve_bluetooth_interval_ms(model)
        data_stream = _CountingStream(
            iter_print_data(
                model,
                args.path,
                _resolve_text_mode(args),
                _resolve_blackening(args),
                _resolve_text_input(args),
                _resolve_text_font(args),
                _resolve_text_columns(args),
                _resolve_text_wrap(args),
                _resolve_trim_side_margins(args),
                _resolve_trim_top_bottom_margins(args),
                _resolve_pdf_pages(args),
                _resolve_pdf_page_gap(args),
                _resolve_feed_padding(args),
            )
        )
        _debug_log(args, f"model={model.model_no}")
        _debug_log(args, f"transport=bluetooth/{device.transport.value} address={device.address}")
        _debug_log(
            args,
            f"chunk_size={chunk_size} interval_ms={interval_ms} baud=n/a payload_bytes=streaming",
        )
        backend = SppBackend(reporter=reporter)
        await backend.connect(device, pairing_hint=device.paired is False)
        try:
            await backend.write_iter(data_stream, chunk_size, interval_ms)
        finally:
            await backend.disconnect()
        _debug_log(args, f"payload_bytes_sent={data_stream.total_bytes}")

    asyncio.run(run())
    return 0


def print_serial(args: argparse.Namespace) -> int:
    registry = PrinterModelRegistry.load()
    resolver = DeviceResolver(registry)
    model = resolver.require_model(args.model)
    baud_rate = _resolve_serial_baud(args)
    chunk_size = _resolve_serial_chunk_size(args, model)
    interval_ms = _resolve_serial_interval_ms(args, model)
    data_stream = _CountingStream(
        iter_print_data(
            model,
            args.path,
            _resolve_text_mode(args),
            _resolve_blackening(args),
            _resolve_text_input(args),
            _resolve_text_font(args),
            _resolve_text_columns(args),
            _resolve_text_wrap(args),
            _resolve_trim_side_margins(args),
            _resolve_trim_top_bottom_margins(args),
            _resolve_pdf_pages(args),
            _resolve_pdf_page_gap(args),
            _resolve_feed_padding(args),
        )
    )
    _debug_log(args, f"model={model.model_no}")
    _debug_log(args, f"transport=serial path={args.serial}")
    _debug_log(
        args,
        f"chunk_size={chunk_size} interval_ms={interval_ms} baud={baud_rate} payload_bytes=streaming",
    )

    async def run() -> None:
        transport = SerialTransport(args.serial, baud_rate=baud_rate)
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
        device = await resolver.resolve_printer_device(args.bluetooth)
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
        backend = SppBackend(reporter=reporter)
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
    data = build_paper_motion_data(model, action)
    _debug_log(args, f"model={model.model_no}")
    _debug_log(args, f"transport=serial path={args.serial}")
    _debug_log(
        args,
        f"chunk_size={chunk_size} interval_ms={interval_ms} baud={baud_rate} payload_bytes={len(data)}",
    )

    async def run() -> None:
        transport = SerialTransport(args.serial, baud_rate=baud_rate)
        await transport.write(data, chunk_size, interval_ms)

    asyncio.run(run())
    return 0


def main() -> int:
    reporter = reporting.Reporter([reporting.StderrSink()])
    emit_startup_warnings(reporter)
    if len(sys.argv) == 1:
        try:
            return launch_gui()
        except ModuleNotFoundError as exc:
            if exc.name == "_tkinter":
                reporter.error(detail=_tkinter_missing_message(), exc=exc)
                return 2
            raise
    args = parse_args()
    try:
        _validate_serial_options(args)
    except ValueError as exc:
        reporter.error(detail=str(exc), exc=exc)
        return 2
    if args.list_models:
        return list_models()
    if args.scan:
        return scan_devices(reporter)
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
    try:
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
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
