"""Persistent CLI defaults stored as JSON (keys mirror the CLI option names)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Mapping

CONFIG_ENV_VAR = "TIMINIPRINT_CONFIG"
DEFAULT_SERVER_PORT = 8765
DEFAULT_IDLE_TIMEOUT_S = 600

TRANSPORT_KEYS: Dict[str, type] = {
    "serial": str,
    "bluetooth": str,
    "model": str,
    "baud": int,
    "chunk_size": int,
    "interval_ms": int,
    "serial_open_delay_ms": int,
    "rtscts": bool,
    "xonxoff": bool,
    "dsrdtr": bool,
}
# Options that may also change per job (sent by the CLI client to the print server).
PRINT_OPTION_KEYS: Dict[str, type] = {
    "darkness": int,
    "text_font": str,
    "text_columns": int,
    "text_hard_wrap": bool,
    "receipt": bool,
    "line_spacing": int,
    "pdf_pages": str,
    "pdf_page_gap": int,
    "feed_padding": int,
    "trim_side_margins": bool,
    "trim_top_bottom_margins": bool,
    "force_text_mode": bool,
    "force_image_mode": bool,
    "print_speed": int,
    "energy": int,
}
_RANGES = {"darkness": (1, 5), "print_speed": (1, 255), "energy": (1, 65535)}
SERVER_KEYS: Dict[str, type] = {
    "server_port": int,
    "idle_timeout": int,
}
CONFIG_KEYS: Dict[str, type] = {**TRANSPORT_KEYS, **PRINT_OPTION_KEYS, **SERVER_KEYS}

_TRUE_STRINGS = {"1", "true", "yes", "on"}
_FALSE_STRINGS = {"0", "false", "no", "off"}


def default_config_path() -> Path:
    override = os.environ.get(CONFIG_ENV_VAR)
    if override:
        return Path(override).expanduser()
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "timiniprint" / "config.json"


def load_config(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in config file {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"Config file {path} must contain a JSON object")
    return validate_config(raw, source=str(path))


def save_config(path: Path, values: Mapping[str, Any]) -> None:
    clean = validate_config(values, source=str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def validate_config(values: Mapping[str, Any], source: str = "config") -> Dict[str, Any]:
    clean: Dict[str, Any] = {}
    for key, value in values.items():
        expected = CONFIG_KEYS.get(key)
        if expected is None:
            raise ValueError(f"Unknown key '{key}' in {source}. Allowed keys: {', '.join(sorted(CONFIG_KEYS))}")
        if value is None:
            continue
        if not _has_type(value, expected):
            raise ValueError(f"'{key}' in {source} must be of type {expected.__name__}")
        clean[key] = value
    for key, (low, high) in _RANGES.items():
        value = clean.get(key)
        if value is not None and not low <= value <= high:
            raise ValueError(f"'{key}' in {source} must be between {low} and {high}")
    return clean


def coerce_option(key: str, raw: str) -> Any:
    """Convert a string value (e.g. from a URL query) to the type of a print option."""
    expected = PRINT_OPTION_KEYS.get(key)
    if expected is None:
        raise ValueError(f"Unknown print option '{key}'. Allowed: {', '.join(sorted(PRINT_OPTION_KEYS))}")
    if expected is bool:
        lowered = raw.strip().lower()
        if lowered in _TRUE_STRINGS:
            return True
        if lowered in _FALSE_STRINGS:
            return False
        raise ValueError(f"Print option '{key}' must be a boolean (1/0, true/false)")
    if expected is int:
        try:
            value = int(raw)
        except ValueError:
            raise ValueError(f"Print option '{key}' must be an integer") from None
        validate_config({key: value}, source="request")
        return value
    return raw


def _has_type(value: Any, expected: type) -> bool:
    if expected is int:
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, expected)
