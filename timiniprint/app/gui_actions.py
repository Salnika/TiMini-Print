from __future__ import annotations

import os

from .. import reporting
from ..rendering.converters.text import TextConverter
from ..transport.bluetooth.types import DeviceTransport

PAPER_MOTION_INTERVAL_MS = 1000


def scan(gui) -> None:
    gui._queue_status(reporting.STATUS_SCAN_START)

    def done(fut):
        try:
            devices, failures = fut.result()
            filtered = gui.resolver.filter_printer_devices(devices)
            gui.queue.put(("devices", filtered))
            for failure in failures:
                if failure.transport == DeviceTransport.BLE:
                    gui._queue_warning(reporting.WARNING_SCAN_BLE_FAILED, detail=str(failure.error))
                else:
                    gui._queue_warning(reporting.WARNING_SCAN_CLASSIC_FAILED, detail=str(failure.error))
            gui._queue_status(reporting.STATUS_SCAN_DONE, count=len(filtered))
        except Exception as exc:
            gui._queue_error(reporting.ERROR_SCAN_FAILED, detail=str(exc), exc=exc)

    gui.ble_loop.submit(gui.backend.scan_with_failures(), callback=done)


def connect(gui) -> None:
    label = gui.device_var.get()
    device = gui.device_map.get(label)
    if not device:
        gui._queue_error(reporting.ERROR_NO_DEVICE)
        return
    gui._queue_status(reporting.STATUS_CONNECT_START)
    gui.queue.put(("connecting", True))

    def done(fut):
        try:
            fut.result()
            gui._queue_status(reporting.STATUS_CONNECT_DONE)
            gui.queue.put(("connected", device))
        except Exception as exc:
            gui._queue_error(reporting.ERROR_CONNECT_FAILED, detail=str(exc), exc=exc)
            gui.queue.put(("connecting", False))

    gui.ble_loop.submit(
        gui.backend.connect(device, pairing_hint=device.paired is False),
        callback=done,
    )


def toggle_connection(gui) -> None:
    if gui.runtime.connecting:
        return
    if gui.connected_model:
        gui.disconnect()
    else:
        gui.connect()


def disconnect(gui) -> None:
    gui._queue_status(reporting.STATUS_DISCONNECT_START)

    def done(fut):
        try:
            fut.result()
            gui._queue_status(reporting.STATUS_DISCONNECT_DONE)
            gui.queue.put(("disconnected", None))
        except Exception as exc:
            gui._queue_error(reporting.ERROR_DISCONNECT_FAILED, detail=str(exc), exc=exc)

    gui.ble_loop.submit(gui.backend.disconnect(), callback=done)


def print_file(gui) -> None:
    from ..printing import PrintJobBuilder, PrintSettings

    label = gui.device_var.get()
    device = gui.device_map.get(label)
    if not device:
        gui._queue_error(reporting.ERROR_NO_DEVICE)
        return
    path = gui.file_var.get().strip()
    if not path:
        gui._queue_error(reporting.ERROR_NO_FILE)
        return
    model = gui.connected_model
    if not model:
        gui._queue_error(reporting.ERROR_MODEL_NOT_DETECTED)
        return
    ext = os.path.splitext(path)[1].lower()
    pdf_pages = None
    pdf_page_gap_mm = 0
    if ext == ".pdf":
        pdf_pages = gui.pdf_pages_var.get().strip() or None
        pdf_page_gap_mm = int(gui.pdf_gap_var.get())
    settings = PrintSettings(
        text_mode=gui.text_mode_var.get(),
        blackening=gui.darkness_var.get(),
        text_font=gui.text_font_var.get().strip() or None,
        text_columns=gui.text_columns_var.get(),
        text_wrap=gui.text_wrap_var.get(),
        trim_side_margins=gui.trim_margins_var.get(),
        trim_top_bottom_margins=gui.trim_top_bottom_margins_var.get(),
        pdf_pages=pdf_pages,
        pdf_page_gap_mm=pdf_page_gap_mm,
    )
    builder = PrintJobBuilder(model, settings)

    def done(fut):
        try:
            fut.result()
            gui._queue_status(reporting.STATUS_PRINT_SENT)
        except Exception as exc:
            gui._queue_error(reporting.ERROR_PRINT_FAILED, detail=str(exc), exc=exc)

    async def run() -> None:
        if not gui.backend.is_connected():
            await gui.backend.connect(device, pairing_hint=device.paired is False)
        gui._queue_status(reporting.STATUS_PRINTING)
        data = builder.build_from_file(path)
        await gui.backend.write(data, model.img_mtu or 180, model.interval_ms or 4)

    gui._queue_status(reporting.STATUS_PRINTING)
    gui.ble_loop.submit(run(), callback=done)


def start_paper_motion(gui, action: str) -> None:
    if action not in {"feed", "retract"}:
        return
    stop_paper_motion(gui)
    if action == "feed":
        gui._queue_status(reporting.STATUS_PAPER_FEED)
    else:
        gui._queue_status(reporting.STATUS_PAPER_RETRACT)
    gui.runtime.paper_motion_action = action
    send_paper_motion(gui, action)
    schedule_paper_motion(gui)


def schedule_paper_motion(gui) -> None:
    if not gui.runtime.paper_motion_action:
        return
    gui.runtime.paper_motion_job = gui.after(PAPER_MOTION_INTERVAL_MS, gui._paper_motion_tick)


def paper_motion_tick(gui) -> None:
    if not gui.runtime.paper_motion_action:
        return
    send_paper_motion(gui, gui.runtime.paper_motion_action)
    schedule_paper_motion(gui)


def stop_paper_motion(gui, *_args) -> None:
    gui.runtime.paper_motion_action = None
    if gui.runtime.paper_motion_job is not None:
        gui.after_cancel(gui.runtime.paper_motion_job)
        gui.runtime.paper_motion_job = None


def send_paper_motion(gui, action: str) -> None:
    if gui.runtime.paper_motion_busy:
        return
    label = gui.device_var.get()
    device = gui.device_map.get(label)
    if not device:
        gui._queue_error(reporting.ERROR_NO_DEVICE)
        stop_paper_motion(gui)
        return
    model = gui.connected_model
    if not model:
        gui._queue_error(reporting.ERROR_MODEL_NOT_DETECTED)
        stop_paper_motion(gui)
        return

    from ..protocol import advance_paper_cmd, retract_paper_cmd

    if action == "feed":
        data = advance_paper_cmd(model.dev_dpi, model.new_format)
    else:
        data = retract_paper_cmd(model.dev_dpi, model.new_format)
    gui.runtime.paper_motion_busy = True

    async def run() -> None:
        if not gui.backend.is_connected():
            await gui.backend.connect(device, pairing_hint=device.paired is False)
        if action == "feed":
            gui._queue_status(reporting.STATUS_PAPER_FEED)
        else:
            gui._queue_status(reporting.STATUS_PAPER_RETRACT)
        await gui.backend.write(data, model.img_mtu or 180, model.interval_ms or 4)

    def done(fut):
        gui.runtime.paper_motion_busy = False
        try:
            fut.result()
        except Exception as exc:
            gui._queue_error(reporting.ERROR_PAPER_MOTION_FAILED, detail=str(exc), exc=exc)
            stop_paper_motion(gui)

    gui.ble_loop.submit(run(), callback=done)


def configure_text_columns_for_model(gui, model) -> None:
    width = _normalized_width(model.width)
    default_columns = TextConverter.default_columns_for_width(width)
    min_columns = max(5, int(round(default_columns * 0.5)))
    max_columns = max(min_columns + 1, int(round(default_columns * 1.5)))
    gui.text_columns_scale.configure(from_=min_columns, to=max_columns)
    gui.text_columns_var.set(default_columns)


def _normalized_width(width: int) -> int:
    if width % 8 == 0:
        return width
    return width - (width % 8)
