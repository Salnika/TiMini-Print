from __future__ import annotations

import importlib.util
import unittest
import warnings
from pathlib import Path

EXPORTER_PATH = Path(__file__).resolve().parent.parent / "tools" / "export_fixtures.py"


def _load_exporter():
    spec = importlib.util.spec_from_file_location("export_fixtures", EXPORTER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MobileFixtureTests(unittest.TestCase):
    def test_typescript_fixtures_match_the_python_encoder(self) -> None:
        exporter = _load_exporter()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            expected = exporter.render_fixtures()

        self.assertEqual(
            exporter.FIXTURE_PATH.read_text(encoding="utf-8"),
            expected,
            "mobile fixtures are out of date: run python3 tools/export_fixtures.py",
        )


if __name__ == "__main__":
    unittest.main()
