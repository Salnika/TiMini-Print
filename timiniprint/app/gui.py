# TODO: DO NOT READ. This code is waiting to be rewritten :P
# One day I’ll refactor the whole GUI properly;
# for now, the terrible single-file monolith stays.

from __future__ import annotations

import asyncio
import os
import queue
import threading
import tkinter as tk
from tkinter import filedialog, ttk

from .diagnostics import emit_startup_warnings
from .gui_state import GuiRuntimeState
from . import gui_actions, gui_widgets
from .. import reporting
from ..devices import DeviceResolver, PrinterModelRegistry
from ..transport.bluetooth import DeviceInfo, SppBackend
from ..transport.bluetooth.types import DeviceTransport

PAPER_MOTION_INTERVAL_MS = 1000


class BleLoop:
    def __init__(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def submit(self, coro, callback=None):
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        if callback:
            future.add_done_callback(callback)
        return future


class TiMiniPrintGUI(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        emit_startup_warnings()
        self.title("TiMini Print")
        self.resizable(True, True)

        self.registry = PrinterModelRegistry.load()
        self.resolver = DeviceResolver(self.registry)
        self.ble_loop = BleLoop()
        self.queue: queue.Queue = queue.Queue()
        self.reporter = reporting.Reporter(
            [
                reporting.QueueStatusSink(self.queue, show_warnings=True),
                reporting.StderrSink(),
            ]
        )
        self.backend = SppBackend(reporter=self.reporter)

        self.devices = []
        self.device_map = {}

        self.device_var = tk.StringVar()
        self.model_var = tk.StringVar(value="")
        self.file_var = tk.StringVar()
        self.text_mode_var = tk.BooleanVar(value=False)
        self.darkness_var = tk.IntVar(value=3)
        self.text_font_var = tk.StringVar()
        self.text_columns_var = tk.IntVar(value=35)
        self.text_wrap_var = tk.BooleanVar(value=True)
        self.trim_margins_var = tk.BooleanVar(value=True)
        self.trim_top_bottom_margins_var = tk.BooleanVar(value=True)
        self.pdf_pages_var = tk.StringVar()
        self.pdf_gap_var = tk.IntVar(value=0)
        self.status_var = tk.StringVar(
            value=reporting.MessageCatalog.resolve("status", reporting.STATUS_IDLE) or "Idle"
        )
        self.connected_model = None
        self.runtime = GuiRuntimeState()
        self._connecting = False
        self._paper_motion_action = None
        self._paper_motion_job = None
        self._paper_motion_busy = False
        self._layout_ready = False
        self.file_var.trace_add("write", self._on_file_path_change)

        self._build_ui()
        self.update_idletasks()
        self.minsize(int(self.winfo_reqwidth()*.9), self.winfo_reqheight())

        self._layout_ready = True
        self._set_connected_state(False)
        self.after(100, self._process_queue)
        self.after(200, self.scan)

    @property
    def _connecting(self) -> bool:
        return self.runtime.connecting

    @_connecting.setter
    def _connecting(self, value: bool) -> None:
        self.runtime.connecting = bool(value)

    @property
    def _paper_motion_action(self):
        return self.runtime.paper_motion_action

    @_paper_motion_action.setter
    def _paper_motion_action(self, value) -> None:
        self.runtime.paper_motion_action = value

    @property
    def _paper_motion_job(self):
        return self.runtime.paper_motion_job

    @_paper_motion_job.setter
    def _paper_motion_job(self, value) -> None:
        self.runtime.paper_motion_job = value

    @property
    def _paper_motion_busy(self) -> bool:
        return self.runtime.paper_motion_busy

    @_paper_motion_busy.setter
    def _paper_motion_busy(self, value: bool) -> None:
        self.runtime.paper_motion_busy = bool(value)

    @property
    def _layout_ready(self) -> bool:
        return self.runtime.layout_ready

    @_layout_ready.setter
    def _layout_ready(self, value: bool) -> None:
        self.runtime.layout_ready = bool(value)

    def _build_ui(self) -> None:
        gui_widgets.build_ui(self)

    def _process_queue(self) -> None:
        while True:
            try:
                action, payload = self.queue.get_nowait()
            except queue.Empty:
                break
            if action == "status":
                self.status_var.set(payload)
            elif action == "devices":
                self.devices = payload
                self.device_map = {self._device_label(d): d for d in payload}
                values = list(self.device_map.keys())
                self.device_combo["values"] = values
                current = self.device_var.get()
                if values:
                    if current in self.device_map:
                        self.device_var.set(current)
                    elif not self.connected_model:
                        self.device_var.set(values[0])
                else:
                    self.device_var.set("")
            elif action == "connected":
                device = payload
                if device:
                    device = self._mark_device_paired(device)
                self._set_connected_state(True, device)
            elif action == "disconnected":
                self._set_connected_state(False)
            elif action == "error":
                self.status_var.set(f"Error: {payload}")
            elif action == "connecting":
                self._set_connecting_state(bool(payload))
        self.after(100, self._process_queue)

    def _device_label(self, device) -> str:
        name = device.name or ""
        transport = f" [{device.transport.value}]"
        status = " [unpaired]" if device.paired is False else ""
        if name:
            return f"{name} ({device.address}){transport}{status}"
        return f"{device.address}{transport}{status}"

    def _mark_device_paired(self, device: DeviceInfo) -> DeviceInfo:
        updated_devices = []
        updated = DeviceInfo(
            name=device.name or "",
            address=device.address,
            paired=True,
            transport=device.transport,
        )
        found = False
        for item in self.devices:
            if item.address == device.address:
                name = item.name or updated.name
                updated = DeviceInfo(
                    name=name,
                    address=item.address,
                    paired=True,
                    transport=item.transport,
                )
                updated_devices.append(updated)
                found = True
            else:
                updated_devices.append(item)
        if not found:
            updated_devices.append(updated)
        self.devices = updated_devices
        self.device_map = {self._device_label(d): d for d in updated_devices}
        values = list(self.device_map.keys())
        self.device_combo["values"] = values
        self.device_var.set(self._device_label(updated))
        return updated

    def _queue_status(self, key: str, **ctx) -> None:
        self.reporter.status(key, **ctx)

    def _queue_warning(self, key: str, detail=None, **ctx) -> None:
        self.reporter.warning(key, detail=detail, **ctx)

    def _queue_error(self, key: str, detail=None, exc=None, **ctx) -> None:
        self.reporter.error(key, detail=detail, exc=exc, **ctx)

    def scan(self) -> None:
        gui_actions.scan(self)

    def connect(self) -> None:
        gui_actions.connect(self)

    def toggle_connection(self) -> None:
        gui_actions.toggle_connection(self)

    def disconnect(self) -> None:
        gui_actions.disconnect(self)

    def browse(self) -> None:
        path = filedialog.askopenfilename(
            title="Select file",
            filetypes=[
                ("Supported", "*.png *.jpg *.jpeg *.gif *.bmp *.pdf *.txt"),
                ("All files", "*.*"),
            ],
        )
        if path:
            self.file_var.set(path)

    def browse_text_font(self) -> None:
        path = filedialog.askopenfilename(
            title="Select font",
            filetypes=[
                ("Fonts", "*.ttf *.otf *.ttc"),
                ("All files", "*.*"),
            ],
        )
        if path:
            self.text_font_var.set(path)

    def clear_text_font(self) -> None:
        self.text_font_var.set("")

    def _on_file_path_change(self, *_args) -> None:
        path = self.file_var.get()
        self._set_text_mode_for_path(path)
        self._update_option_sections(path)

    def _set_text_mode_for_path(self, path: str) -> None:
        path = path.strip()
        if not path:
            self.text_mode_var.set(False)
            return
        ext = os.path.splitext(path)[1].lower()
        self.text_mode_var.set(ext == ".txt")

    def _update_option_sections(self, path: str) -> None:
        ext = os.path.splitext(path.strip())[1].lower()
        self._set_section_visible(self.text_frame, ext == ".txt")
        self._set_section_visible(self.pdf_frame, ext == ".pdf")
        self._refresh_min_height()

    def _set_section_visible(self, frame: ttk.LabelFrame, visible: bool) -> None:
        if visible:
            if not frame.winfo_manager():
                frame.pack(before=self.action_frame, fill="x", padx=10, pady=10)
            return
        if frame.winfo_manager():
            frame.pack_forget()

    def _refresh_min_height(self) -> None:
        if not self._layout_ready:
            return
        self.update_idletasks()
        min_width, _min_height = self.minsize()
        req_height = self.winfo_reqheight()
        if req_height > 0:
            self.minsize(min_width, req_height)

    def print_file(self) -> None:
        gui_actions.print_file(self)

    def _start_paper_motion(self, action: str) -> None:
        gui_actions.start_paper_motion(self, action)

    def _schedule_paper_motion(self) -> None:
        gui_actions.schedule_paper_motion(self)

    def _paper_motion_tick(self) -> None:
        gui_actions.paper_motion_tick(self)

    def _stop_paper_motion(self, *_args) -> None:
        gui_actions.stop_paper_motion(self, *_args)

    def _send_paper_motion(self, action: str) -> None:
        gui_actions.send_paper_motion(self, action)

    def _set_connected_state(self, connected: bool, device=None) -> None:
        self._connecting = False
        self.connected_model = None
        if connected and device:
            try:
                match = self.resolver.resolve_model_with_origin(device.name or "", address=device.address)
            except Exception as exc:
                self._queue_error(reporting.ERROR_MODEL_NOT_DETECTED, detail=str(exc), exc=exc)
                self.ble_loop.submit(self.backend.disconnect())
                self._set_connected_state(False)
                return
            self.connected_model = match.model
            self.model_var.set(match.model.model_no)
            if match.used_alias:
                self._queue_warning(
                    reporting.WARNING_MODEL_ALIAS,
                    detail="Model detected via alias; using standard settings. Please help us tune better parameters.",
                )
            self._set_device_combo_state(False)
            self._set_widget_state(self.refresh_button, False)
            self._set_widget_state(self.file_entry, True)
            self._set_widget_state(self.browse_button, True)
            self._set_widget_state(self.text_mode_check, True)
            self._set_widget_state(self.darkness_scale, True)
            self._set_widget_state(self.darkness_value_label, True)
            self._set_widget_state(self.text_font_entry, True)
            self._set_widget_state(self.text_font_browse, True)
            self._set_widget_state(self.text_font_clear, True)
            self._set_widget_state(self.text_columns_scale, True)
            self._set_widget_state(self.text_columns_value_label, True)
            self._set_widget_state(self.text_wrap_check, True)
            self._set_widget_state(self.trim_margins_check, True)
            self._set_widget_state(self.trim_top_bottom_margins_check, True)
            self._set_widget_state(self.pdf_pages_entry, True)
            self._set_widget_state(self.pdf_gap_scale, True)
            self._set_widget_state(self.pdf_gap_value_label, True)
            self._set_widget_state(self.feed_button, True)
            self._set_widget_state(self.retract_button, True)
            self._set_widget_state(self.print_button, True)
            self._set_connection_button("Disconnect", True)
            self._configure_text_columns(match.model)
            return

        self.model_var.set("")
        self._set_device_combo_state(True)
        self._set_widget_state(self.refresh_button, True)
        self._set_widget_state(self.file_entry, False)
        self._set_widget_state(self.browse_button, False)
        self._set_widget_state(self.text_mode_check, False)
        self._set_widget_state(self.darkness_scale, False)
        self._set_widget_state(self.darkness_value_label, False)
        self._set_widget_state(self.text_font_entry, False)
        self._set_widget_state(self.text_font_browse, False)
        self._set_widget_state(self.text_font_clear, False)
        self._set_widget_state(self.text_columns_scale, False)
        self._set_widget_state(self.text_columns_value_label, False)
        self._set_widget_state(self.text_wrap_check, False)
        self._set_widget_state(self.trim_margins_check, False)
        self._set_widget_state(self.trim_top_bottom_margins_check, False)
        self._set_widget_state(self.pdf_pages_entry, False)
        self._set_widget_state(self.pdf_gap_scale, False)
        self._set_widget_state(self.pdf_gap_value_label, False)
        self._set_widget_state(self.feed_button, False)
        self._set_widget_state(self.retract_button, False)
        self._set_widget_state(self.print_button, False)
        self._set_connection_button("Connect", True)
        self._stop_paper_motion()

    def _configure_text_columns(self, model) -> None:
        gui_actions.configure_text_columns_for_model(self, model)

    @staticmethod
    def _normalized_width(width: int) -> int:
        if width % 8 == 0:
            return width
        return width - (width % 8)

    def _set_connecting_state(self, connecting: bool) -> None:
        self._connecting = connecting
        if connecting:
            self._set_device_combo_state(False)
            self._set_widget_state(self.refresh_button, False)
            self._set_connection_button("Connecting...", False)
            return
        if self.connected_model:
            return
        self._set_device_combo_state(True)
        self._set_widget_state(self.refresh_button, True)
        self._set_connection_button("Connect", True)

    def _set_connection_button(self, label: str, enabled: bool) -> None:
        self.connection_button.configure(text=label)
        self._set_widget_state(self.connection_button, enabled)

    @staticmethod
    def _set_widget_state(widget, enabled: bool) -> None:
        if isinstance(widget, ttk.Widget):
            if enabled:
                widget.state(["!disabled"])
            else:
                widget.state(["disabled"])
            return
        state = "normal" if enabled else "disabled"
        widget.configure(state=state)

    def _set_device_combo_state(self, enabled: bool) -> None:
        state = "readonly" if enabled else "disabled"
        self.device_combo.configure(state=state)
