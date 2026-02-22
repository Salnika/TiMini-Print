# TiMini Print Bluetooth Printer Tool
[![CI](https://github.com/Dejniel/TiMini-Print/actions/workflows/ci.yml/badge.svg)](https://github.com/Dejniel/TiMini-Print/actions/workflows/ci.yml)

Alternative desktop software for Chinese Bluetooth thermal printers that use proprietary protocols (not ESC/POS), as a replacement for apps like “Tiny Print”, “Fun Print”, or “iBleem”.
It supports almost all mini printers! Check the huge list of [supported Bluetooth printer models](#supported-printer-models), or report missing ones.
It lets you print images, PDFs, or plain text from your computer. It supports both a GUI and a “fire-and-forget” CLI mode.

These printers are often sold on AliExpress and under generic names such as “thermal printer”, “mini printer”, or “cat printer”.
TiMini Print works on Windows, Linux, and macOS as a standalone tool without a system printer driver (it does not emulate a driver or print spooler)

![TiMini Print LOGO EMX-040256 Printer Psi Patrol](EMX_040256.jpg)

## We need you!
- This project is open source! Your small monthly support on [Buy Me a Coffee](https://buymeacoffee.com/dejniel) can make a real difference and help keep it going—even a one-time donation helps. Building and maintaining a project like this takes a lot of time; if you find it useful, please consider supporting it so I can keep improving it: [support the project](https://buymeacoffee.com/dejniel)
- If you're a developer, contributions and bug reports are always welcome—please jump in. Especially if you use or build on non-Linux systems, please consider contributing fixes or improvements

## Requirements
- Python 3.8+
- pip install -r requirements.txt

## Quick start (GUI)
- If no arguments are provided, a GUI opens. You can scan, connect or disconnect with one button,
  choose a file, and print. Run with no arguments:
  python3 timiniprint.py

## Quick start (CLI)
- Print to the first supported Bluetooth printer:
  python3 timiniprint.py /path/to/file.pdf

- Print to a specific Bluetooth printer:
  python3 timiniprint.py --bluetooth "PRINTER_NAME" /path/to/file.pdf

- Print via a serial port (skip Bluetooth connection):
  python3 timiniprint.py --serial /dev/rfcomm0 --model A200 /path/to/file.pdf

- Print via serial with explicit transport tuning:
  python3 timiniprint.py --serial /dev/rfcomm0 --model A200 --baud 115200 --chunk-size 256 --interval-ms 2 /path/to/file.pdf

- Print raw text without creating a file:
  python3 timiniprint.py --text "Hello from CLI"

- List available printer models:
  python3 timiniprint.py --list-models

- Scan for supported printers:
  python3 timiniprint.py --scan

- Print with debug diagnostics:
  python3 timiniprint.py --debug --serial /dev/rfcomm0 --model A200 --text "Hello from CLI"

### Notes
- Any CLI option/argument disables the GUI (no arguments = GUI mode)
- If `--bluetooth` is omitted, the first supported printer found is used
- For `--serial`, you must pass `--model` (see `--list-models`)
- For Bluetooth printing, you can pass `--model` to override auto-detection
- `--baud`, `--chunk-size`, and `--interval-ms` are serial-only options
- Paper-saving defaults are enabled: PDF page gap defaults to `0` mm and end-of-job feed padding defaults to `0` (use `--feed-padding` to add trailing margin if needed)
- `--debug` prints model, transport/path, transfer settings, and payload size to stderr
- If a model has ambiguous case-insensitive duplicates (example: `X6H`/`X6h`), use exact-case model values from `--list-models`.

## Tooling
- Regenerate model data from a decompiled `PrintModelUtils.java` source:
  python3 tools/generate_models.py --source /path/to/PrintModelUtils.java --out timiniprint/data/printer_models.json
- If `--source` is omitted, the script tries its default decompiler path and exits with a clear error if missing.

## Model registry integrity policy
- On load, the registry validates duplicate `model_no` values and `head_name` collisions.
- If duplicates point to equivalent print profiles, runtime stays deterministic: first entry wins and a `RuntimeWarning` lists the conflicting entries.
- If duplicates/collisions point to conflicting print profiles, lookup for that key is blocked with `PrinterModelLookupConflictError` instead of silently picking an entry.
- Device-name detection (`detect_from_device_name`) stays non-fatal for scan flows: it emits a warning and returns no match for ambiguous keys.

## Tests
- Run the unit test suite (standard library `unittest`):
  python3 -m unittest discover -s tests -p 'test_*.py'
- CI runs the same suite on GitHub Actions: `.github/workflows/ci.yml`.

## Release Notes
- Changelog: [CHANGELOG.md](CHANGELOG.md)
- Latest notes: [docs/release-notes-2026-02-22.md](docs/release-notes-2026-02-22.md)

## Supported formats
- Images: .png .jpg .jpeg .gif .bmp
- PDF: prints all pages
- Text: .txt (monospace bold, word-wrapped by default)

## Notes
- Theoretically, I support Windows, macOS, and Linux, but I test builds only on Ubuntu-like systems—if you need to run this elsewhere, please report issues or submit a fix :P
- Windows + Python 3.13+: installing `winsdk` may require building binaries during download
- On macOS, only BLE (Bluetooth Low Energy) devices work for now
- Protocol integration guide: [docs/protocol.md](docs/protocol.md)

## Supported printer models
A200, A33, A41II, A41III, A42II, A43, A4300, CMT-0510, CP01, D1, D100, DL GE225, DL X2, DL X2 Pro,
DL X7, DL X7 Pro, DT1-0, DTR-R0, DY03, DY49, EMX-040256, FC02, GB02SH, GB03PH, GB03PL, GB03SH,
GB03SL, GL-VS9, GT09, GT10, GV-MA211, GW08, GW09, HD1, HT0125, IM.04, IprintIt Printer,
JRX01, KF-5, LGM01, LP6, Label Printer CPLM10, Luxorp.PX10, ML-MP-01, MPA81, MV-B530, Mini Printer
CTP500, P2, P4, P5, P6, P7H, PT001, Pocket Printer, Professional Printer CTP100LG, QDID, QDX01,
ROSSMANN, RS9000, SC03H, Seznik Echo, Seznik Neo, Shipping Printer CTP800BD, Shipping Printer
CTP750BY, TCM690464, U1, UXPORTMIP, WL01, X103H, X103h, X16, XC9, YK06, YT01, ZHHC, ZP801, ZP802, ZPA4Z1,
0019B-C, 0019B-D, 15P3, 58P5, AI01, AN01, DY01, Ewtto ET-Z0504, FL01, GB01, GB02, GB03, GB04, GB05,
GB06, GT01, GT02, GT03, GT04, GT08, JX001 JX01, JX002 JX02, JX003 JX03, JX004 JX04, JX005 JX05,
JX006 JX06, JXM800 GG-D2100, LP100 LY10, LT01, LY01, LY02, LY03,
LY05, LY10, LY11, M01, M2, MX05, MX06, MX08, MX09, MX10, MX11, P1, P10, P5AI, P7, PR02, PR07, PR30, PR35, PR88, PR89, PR893, RT034h,
S01, S101, S102, XiaoWa, SC03, SC03h, SC04, SC04h, SC05, wts07, X1, X100, X101H, X102, X2H, X2h, X5,
X5H, X5HP, X5h, X6, X6H, X6HP, X6h, X7, X7H, X7HP, X7h, X8, X8-L, X8-W, X9, XW001 PR20, XW002 PR30,
XW003 PR25, XW004 PR35, XW005 PR88, XW006 PR89, XW007 PR893, XW008 PR02, XW009 PR07

Alias-based Bluetooth name prefixes (mapped to GT01-/GT02- defaults): YT02, MX01, MX02, MX03,
MX07, MINIPRINTER, JL-BR22, URBANWORXKIDSCAMERA, CYLOBTPRINTER, MXTP-100, AZ-P2108X, MX12, PD01, XOPOPPY, MX13,
BQ01, BQ02, EWTTOET-Z0499, BQ05, BQ06, BQ07, BQ7A, BQ7B, BQ08, BQ95, BQ96, MXW009, MXW010, EWTTOET-N3689,
EWTTOET-N3687, MXPC-100, KP-IM606, BQ95B, BQ03, BQ95C, BQ06B, K06
