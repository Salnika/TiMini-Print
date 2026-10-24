# Changelog

## Unreleased (2026-02-22)

### Added
- Bluetooth scan now merges Classic + BLE discovery results with partial-failure reporting.
- Serial CLI overrides: `--baud`, `--chunk-size`, `--interval-ms`.
- CLI diagnostics flag: `--debug`.
- Streaming print pipeline (`iter_*` protocol/build APIs and transport `write_iter`) to reduce peak memory during print jobs.
- Automated unit test suite under `tests/` and GitHub Actions CI workflow.
- GUI modular split:
  - `timiniprint/app/gui_actions.py`
  - `timiniprint/app/gui_widgets.py`
  - `timiniprint/app/gui_state.py`
- Printer flow control: serial and BLE transports read what the printer sends back and hold writes while it asks to pause (`0xAE` messages), failing with a clear error after 30 s.
- `--debug` logs every message received from the printer.
- Config file of CLI option defaults (`~/.config/timiniprint/config.json`, `--config PATH` or `TIMINIPRINT_CONFIG`); `--setup` detects the printer (serial port named after it first, then Bluetooth; Bluetooth LE only on macOS, where writes to the `/dev/cu.<printer>` ports never reach the printer) and saves it with the options given.
- Print server: `--serve` keeps the printer connection open between jobs, runs jobs in order, closes the connection after `--idle-timeout` and reopens it on demand, and takes jobs over a local HTTP API (`/print`, `/feed`, `/retract`, `/status`). The CLI hands jobs to a running server for the same printer (`--no-server` to bypass). See `docs/print-server.md`.
- `SerialTransport.connect()` / `disconnect()` keep the port open across writes.
- Receipt mode `--receipt`: line markup (`# title`, `^ centered`, `> right`, `label | value`, `**larger**`, `---`/`===` rules, `\` escape), bold sans-serif font (system Helvetica Bold on macOS, found by name in `Helvetica.ttc`), compact rows packed to the ink height with `--line-spacing` (default 2 px), half-height blank lines and no trailing blank lines. 23% less paper than plain text on the benchmark receipt. Example in `docs/examples/ticket.txt`.
- `-` as the file path reads the job from standard input (text, or a PDF/PNG/JPEG/GIF detected from its first bytes).
- `--preview PNG` saves the page as it would print, without a printer.
- `--text-font PATH#INDEX` selects a face inside a font collection (`.ttc`).
- `--print-speed` and `--energy` override the model's speed and heating energy (also config keys and print server options).
- Receipt markup: `Label ___` (line to write on by hand), `[box N]` (empty frame N mm high) and `[space N]` (blank space N mm high, kept at the end).
- `--task NAME` prints a task card: creation date, name, optional description (`-d`, printed as written), due date to fill in (`--due` to print one), notes box (`--notes-height`) and 10 mm of blank paper below it.
- End of job: over Bluetooth LE the CLI and the print server wait for the printer to answer the job's final state query (0xA3) before disconnecting or answering, and report `printer done after N s`. The server stops waiting for printers that never answer.
- `tools/bench_receipt.py` (render/encode/pacing benchmark), `tools/fake_printer.py` (end-to-end CLI run, direct or through the print server, against an emulated serial printer) and `tools/probe_x6h.py` (non-printing BLE/serial probe).
- Mobile app scaffold (`mobile/`, Expo SDK 58, TypeScript) with a port of the protocol encoder and printer message parser, checked byte for byte against the Python encoder with fixtures from `tools/export_fixtures.py`; CI type-checks, lints and tests it. Plan: `docs/mobile-app-plan.md`.
- Mobile app screens:
  - task cards with a live preview (port of the receipt markup and layout, drawn with Skia);
  - a visual (WYSIWYG) ticket editor made of blocks, typed in place in the printed font;
  - history to print cards again;
  - printer choice and settings, with paper feed and retract by an adjustable step;
  - Bluetooth LE printing with flow control and end-of-job wait;
  - a `timini://print-task` link for Shortcuts and Siri.

  The markup and task card fixtures check the port against the Python code; `tools/make_app_icon.py` draws the icon.

### Changed
- Transports coalesce protocol packets into MTU-sized writes again (the streaming pipeline wrote one packet per write, each followed by the inter-chunk delay): 431 → 67 writes for a 5 cm receipt.
- BLE writes go to the printer data characteristic (`AE01`) without response when flow control is available, sized to the negotiated MTU, without the fixed 20-byte / 50 ms pacing; on macOS they wait for CoreBluetooth's write queue, and a lost link raises an error instead of silently dropping the data (so the print server reconnects).
- Bluetooth name detection resolves case-variant models (`X6H-` vs `X6h-`) from the exact case of the advertised name instead of filtering the printer out.
- `--bluetooth NAME --model MODEL` can select a device whose name is not in the registry.
- Serial transport tolerates ports without DTR/RTS modem lines.
- Text rendering caches the font lookup (`fc-match`) and the font size fitting.
- Model registry duplicate policy is now explicit:
  - deterministic first-entry behavior for non-ambiguous duplicates
  - blocked case-insensitive lookup for ambiguous duplicates with clear errors
  - exact-case lookup is preferred and can disambiguate conflicting case variants (for example `X6H` vs `X6h`).
- `tools/generate_models.py` now supports `--source` and `--out` and fails with clearer messages.
- `.gitignore` now uses explicit Python/project ignores instead of a catch-all ignore.

### Notes
- Runtime duplicate warnings are emitted at model-registry load to surface data integrity conflicts.
