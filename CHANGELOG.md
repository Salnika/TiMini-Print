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

### Changed
- Model registry duplicate policy is now explicit:
  - deterministic first-entry behavior for non-ambiguous duplicates
  - blocked case-insensitive lookup for ambiguous duplicates with clear errors
  - exact-case lookup is preferred and can disambiguate conflicting case variants (for example `X6H` vs `X6h`).
- `tools/generate_models.py` now supports `--source` and `--out` and fails with clearer messages.
- `.gitignore` now uses explicit Python/project ignores instead of a catch-all ignore.

### Notes
- Runtime duplicate warnings are emitted at model-registry load to surface data integrity conflicts.
