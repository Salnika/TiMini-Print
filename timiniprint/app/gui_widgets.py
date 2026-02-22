from __future__ import annotations

import tkinter as tk
from tkinter import ttk


def build_ui(gui) -> None:
    padding = {"padx": 10, "pady": 6}

    device_frame = ttk.LabelFrame(gui, text="Bluetooth")
    device_frame.pack(fill="x", padx=10, pady=10)
    device_frame.columnconfigure(1, weight=1)

    ttk.Label(device_frame, text="Device:").grid(row=0, column=0, sticky="w", **padding)
    gui.device_combo = ttk.Combobox(device_frame, textvariable=gui.device_var, width=48, state="readonly")
    gui.device_combo.grid(row=0, column=1, sticky="ew", **padding)

    gui.refresh_button = ttk.Button(device_frame, text="Refresh", command=gui.scan)
    gui.refresh_button.grid(row=0, column=2, **padding)
    ttk.Label(device_frame, text="Model:").grid(row=1, column=0, sticky="w", **padding)
    gui.model_label = ttk.Label(device_frame, textvariable=gui.model_var, width=48)
    gui.model_label.grid(row=1, column=1, sticky="ew", **padding)

    gui.connection_button = ttk.Button(device_frame, text="Connect", command=gui.toggle_connection)
    gui.connection_button.grid(row=1, column=2, sticky="e", **padding)

    file_frame = ttk.LabelFrame(gui, text="File")
    file_frame.pack(fill="x", padx=10, pady=10)
    file_frame.columnconfigure(1, weight=1)

    ttk.Label(file_frame, text="Path:").grid(row=0, column=0, sticky="w", **padding)
    gui.file_entry = ttk.Entry(file_frame, textvariable=gui.file_var, width=48)
    gui.file_entry.grid(row=0, column=1, sticky="ew", **padding)
    gui.browse_button = ttk.Button(file_frame, text="Browse", command=gui.browse)
    gui.browse_button.grid(row=0, column=2, **padding)

    options_frame = ttk.LabelFrame(gui, text="Options")
    options_frame.pack(fill="x", padx=10, pady=10)
    checks_frame = ttk.Frame(options_frame)
    checks_frame.grid(row=0, column=0, columnspan=3, sticky="w", **padding)
    gui.text_mode_check = ttk.Checkbutton(
        checks_frame,
        text="Firmware text mode",
        variable=gui.text_mode_var,
    )
    gui.text_mode_check.pack(side="left", padx=(0, 12))
    gui.trim_margins_check = ttk.Checkbutton(
        checks_frame,
        text="Trim side margins",
        variable=gui.trim_margins_var,
    )
    gui.trim_margins_check.pack(side="left", padx=(0, 12))
    gui.trim_top_bottom_margins_check = ttk.Checkbutton(
        checks_frame,
        text="Trim vertical margins",
        variable=gui.trim_top_bottom_margins_var,
    )
    gui.trim_top_bottom_margins_check.pack(side="left")
    ttk.Label(options_frame, text="Darkness:").grid(row=1, column=0, sticky="w", **padding)
    gui.darkness_scale = tk.Scale(
        options_frame,
        from_=1,
        to=5,
        orient="horizontal",
        resolution=1,
        showvalue=False,
        variable=gui.darkness_var,
    )
    gui.darkness_scale.grid(row=1, column=1, sticky="ew", **padding)
    gui.darkness_value_label = ttk.Label(options_frame, textvariable=gui.darkness_var, width=2)
    gui.darkness_value_label.grid(row=1, column=2, sticky="w", **padding)
    options_frame.columnconfigure(1, weight=1)

    gui.text_frame = ttk.LabelFrame(gui, text="Txt Options")
    gui.text_frame.columnconfigure(1, weight=1)
    ttk.Label(gui.text_frame, text="Font:").grid(row=0, column=0, sticky="w", **padding)
    gui.text_font_entry = ttk.Entry(gui.text_frame, textvariable=gui.text_font_var, width=48)
    gui.text_font_entry.grid(row=0, column=1, sticky="ew", **padding)
    gui.text_font_browse = ttk.Button(gui.text_frame, text="Browse", command=gui.browse_text_font)
    gui.text_font_browse.grid(row=0, column=2, **padding)
    gui.text_font_clear = ttk.Button(gui.text_frame, text="Default", command=gui.clear_text_font)
    gui.text_font_clear.grid(row=0, column=3, **padding)
    ttk.Label(gui.text_frame, text="Letters per line:").grid(row=1, column=0, sticky="w", **padding)
    gui.text_columns_scale = tk.Scale(
        gui.text_frame,
        from_=30,
        to=40,
        orient="horizontal",
        resolution=1,
        showvalue=False,
        variable=gui.text_columns_var,
    )
    gui.text_columns_scale.grid(row=1, column=1, sticky="ew", **padding)
    gui.text_columns_value_label = ttk.Label(gui.text_frame, textvariable=gui.text_columns_var, width=4)
    gui.text_columns_value_label.grid(row=1, column=2, sticky="w", **padding)
    gui.text_wrap_check = ttk.Checkbutton(
        gui.text_frame,
        text="Whitespace wrap",
        variable=gui.text_wrap_var,
    )
    gui.text_wrap_check.grid(row=1, column=3, sticky="w", **padding)

    gui.pdf_frame = ttk.LabelFrame(gui, text="PDF Options")
    gui.pdf_frame.columnconfigure(1, weight=1)
    ttk.Label(gui.pdf_frame, text="Pages (e.g. 1-3,5):").grid(row=0, column=0, sticky="w", **padding)
    gui.pdf_pages_entry = ttk.Entry(gui.pdf_frame, textvariable=gui.pdf_pages_var, width=48)
    gui.pdf_pages_entry.grid(row=0, column=1, sticky="ew", **padding)
    ttk.Label(gui.pdf_frame, text="Page gap (mm):").grid(row=1, column=0, sticky="w", **padding)
    gui.pdf_gap_scale = tk.Scale(
        gui.pdf_frame,
        from_=0,
        to=50,
        orient="horizontal",
        resolution=1,
        showvalue=False,
        variable=gui.pdf_gap_var,
    )
    gui.pdf_gap_scale.grid(row=1, column=1, sticky="ew", **padding)
    gui.pdf_gap_value_label = ttk.Label(gui.pdf_frame, textvariable=gui.pdf_gap_var, width=4)
    gui.pdf_gap_value_label.grid(row=1, column=2, sticky="w", **padding)

    gui.action_frame = ttk.Frame(gui)
    gui.action_frame.pack(fill="x", padx=10, pady=10)
    gui.print_button = ttk.Button(gui.action_frame, text="Print", command=gui.print_file)
    gui.retract_button = ttk.Button(gui.action_frame, text="Retract")
    gui.feed_button = ttk.Button(gui.action_frame, text="Feed")
    gui.feed_button.pack(side="left")
    gui.retract_button.pack(side="left", padx=(6, 0))
    gui.print_button.pack(side="right")
    gui.feed_button.bind("<ButtonPress-1>", lambda event: gui._start_paper_motion("feed"))
    gui.feed_button.bind("<ButtonRelease-1>", gui._stop_paper_motion)
    gui.feed_button.bind("<Leave>", gui._stop_paper_motion)
    gui.retract_button.bind("<ButtonPress-1>", lambda event: gui._start_paper_motion("retract"))
    gui.retract_button.bind("<ButtonRelease-1>", gui._stop_paper_motion)
    gui.retract_button.bind("<Leave>", gui._stop_paper_motion)

    status_frame = ttk.Frame(gui)
    status_frame.pack(fill="x", padx=10, pady=10)
    ttk.Label(status_frame, text="Status:").pack(side="left")
    ttk.Label(status_frame, textvariable=gui.status_var).pack(side="left", padx=6)

    gui._update_option_sections(gui.file_var.get())
