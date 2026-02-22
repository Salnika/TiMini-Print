# Release Notes - 2026-02-22

## Summary
- Transport reliability and observability improved (Bluetooth scan merge, serial overrides, debug output).
- Print pipeline now supports streaming chunk generation and streaming transport writes.
- Data-integrity safeguards were added for duplicate model metadata.
- Test coverage and CI were added for protocol, encoding, scan behavior, CLI parsing, PDF page selection, and model lookup integrity.
- GUI code was split into modular action/state/widgets modules while keeping `TiMiniPrintGUI` import path stable.

## User-Visible Changes
- New serial options:
  - `--baud`
  - `--chunk-size`
  - `--interval-ms`
- New debug option:
  - `--debug`
- `tools/generate_models.py` now uses:
  - `--source`
  - `--out`
- CLI printing now streams payload chunks internally (same print output, lower peak memory usage for large jobs).

## Migration Notes
- If a model identifier is duplicated with conflicting profiles in a case-insensitive way, generic lookup may fail with an explicit ambiguity error.
- Use exact-case model identifiers from `python3 timiniprint.py --list-models` to disambiguate entries such as `X6H` vs `X6h`.
- If you have automation around serial settings, you can now pin transport behavior directly with `--baud`, `--chunk-size`, and `--interval-ms`.

## Validation Checklist
- Unit tests:
  - `python3 -m unittest discover -s tests -p 'test_*.py'`
- Smoke checks:
  - `python3 timiniprint.py --list-models`
  - `python3 timiniprint.py --scan` (hardware/platform dependent)
  - `python3 timiniprint.py --debug --serial /dev/null --model A200 --text "smoke"` (expected to fail on non-serial device path after argument parsing/build checks)
