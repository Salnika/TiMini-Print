from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from timiniprint.app.config import (
    CONFIG_ENV_VAR,
    coerce_option,
    default_config_path,
    load_config,
    save_config,
)


class ConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "nested" / "config.json"

    def test_missing_file_gives_no_defaults(self) -> None:
        self.assertEqual(load_config(self.path), {})

    def test_save_and_load_round_trip(self) -> None:
        values = {"serial": "/dev/cu.X6h-AF97", "model": "X6h", "darkness": 4, "rtscts": False, "text_font": None}

        save_config(self.path, values)

        self.assertEqual(
            load_config(self.path),
            {"serial": "/dev/cu.X6h-AF97", "model": "X6h", "darkness": 4, "rtscts": False},
        )

    def test_rejects_unknown_keys_and_wrong_types(self) -> None:
        cases = [
            ('{"serail": "/dev/x"}', "Unknown key 'serail'"),
            ('{"darkness": "4"}', "'darkness'"),
            ('{"server_port": true}', "'server_port'"),
            ('{"darkness": 9}', "between 1 and 5"),
            ('{"print_speed": 0}', "between 1 and 255"),
            ('{"energy": 70000}', "between 1 and 65535"),
            ("[1, 2]", "JSON object"),
            ("{nope", "Invalid JSON"),
        ]
        self.path.parent.mkdir(parents=True)
        for content, message in cases:
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                with self.assertRaises(ValueError) as error:
                    load_config(self.path)
                self.assertIn(message, str(error.exception))

    def test_default_path_honors_env_override(self) -> None:
        with patch.dict(os.environ, {CONFIG_ENV_VAR: str(self.path)}):
            self.assertEqual(default_config_path(), self.path)

    def test_coerce_option_parses_query_values(self) -> None:
        self.assertEqual(coerce_option("darkness", "4"), 4)
        self.assertIs(coerce_option("text_hard_wrap", "true"), True)
        self.assertIs(coerce_option("trim_side_margins", "0"), False)
        self.assertIs(coerce_option("receipt", "yes"), True)
        self.assertEqual(coerce_option("line_spacing", "0"), 0)
        self.assertEqual(coerce_option("pdf_pages", "1-2"), "1-2")
        for key, raw in (("darkness", "9"), ("darkness", "x"), ("text_hard_wrap", "maybe"), ("serial", "/dev/x")):
            with self.subTest(key=key, raw=raw):
                with self.assertRaises(ValueError):
                    coerce_option(key, raw)


if __name__ == "__main__":
    unittest.main()
