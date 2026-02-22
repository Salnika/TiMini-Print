# Development Notes

## Prerequisites
- Python 3.8+
- `pip`
- Optional for real scan tests: a host with Bluetooth support enabled

## Install dependencies
```bash
python3 -m pip install -r requirements.txt
```

## Manual smoke CLI
```bash
python3 timiniprint.py --list-models
```

## Manual scan
```bash
python3 timiniprint.py --scan
```

## Tests
- Status: regression coverage is available with Python standard library `unittest` (protocol, encoding, Bluetooth scan merge behavior, CLI parsing, PDF page selection, model integrity, streaming parity, GUI modular smoke).
- Command: `python3 -m unittest discover -s tests -p 'test_*.py'`.
- CI workflow: `.github/workflows/ci.yml` runs the same command on `push` and `pull_request`.

## Lint
- Status: no lint command/config is currently configured in this repository.
- Command: `N/A`.

## Phase 0 Baseline (2026-02-22)
- `python3 timiniprint.py --list-models`: success (models listed).
- `python3 timiniprint.py --scan`: fails in this environment with no available Bluetooth adapter.
