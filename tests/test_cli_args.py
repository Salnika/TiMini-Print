from __future__ import annotations

import io
import sys
import unittest
from unittest.mock import patch

from timiniprint.app import cli as timini_cli


def _parse(argv: list[str]):
    with patch.object(sys, "argv", ["timiniprint.py", *argv]):
        return timini_cli.parse_args()


class CliArgsTests(unittest.TestCase):
    def test_parse_serial_options(self) -> None:
        args = _parse(
            [
                "--serial",
                "/dev/ttyUSB0",
                "--model",
                "A200",
                "--baud",
                "57600",
                "--chunk-size",
                "256",
                "--interval-ms",
                "3",
                "--text",
                "hello",
            ]
        )
        self.assertEqual(args.serial, "/dev/ttyUSB0")
        self.assertEqual(args.model, "A200")
        self.assertEqual(args.baud, 57600)
        self.assertEqual(args.chunk_size, 256)
        self.assertEqual(args.interval_ms, 3)

    def test_validate_serial_options_requires_serial(self) -> None:
        args = _parse(["--baud", "9600", "--text", "hello"])
        with self.assertRaises(ValueError) as error:
            timini_cli._validate_serial_options(args)
        self.assertIn("require --serial", str(error.exception))

    def test_validate_serial_options_baud_range(self) -> None:
        args = _parse(
            [
                "--serial",
                "/dev/ttyUSB0",
                "--model",
                "A200",
                "--baud",
                "9999999",
                "--text",
                "hello",
            ]
        )
        with self.assertRaises(ValueError) as error:
            timini_cli._validate_serial_options(args)
        self.assertIn("Serial baud", str(error.exception))

    def test_parse_pdf_options(self) -> None:
        args = _parse(
            [
                "--pdf-pages",
                "1,3-5",
                "--pdf-page-gap",
                "8",
                "--feed-padding",
                "3",
                "file.pdf",
            ]
        )
        self.assertEqual(args.pdf_pages, "1,3-5")
        self.assertEqual(args.pdf_page_gap, 8)
        self.assertEqual(args.feed_padding, 3)

    def test_pdf_gap_and_feed_padding_defaults_to_zero(self) -> None:
        args = _parse(["--text", "hello"])
        self.assertEqual(timini_cli._resolve_pdf_page_gap(args), 0)
        self.assertEqual(timini_cli._resolve_feed_padding(args), 0)

    def test_validate_feed_padding_range(self) -> None:
        args = _parse(["--feed-padding", "999", "--text", "hello"])
        with self.assertRaises(ValueError) as error:
            timini_cli._validate_serial_options(args)
        self.assertIn("Feed padding", str(error.exception))

    def test_main_handles_missing_tkinter_in_gui_mode(self) -> None:
        with patch.object(sys, "argv", ["timiniprint.py"]), patch.object(
            timini_cli,
            "launch_gui",
            side_effect=ModuleNotFoundError("No module named '_tkinter'", name="_tkinter"),
        ), patch.object(timini_cli, "emit_startup_warnings"), patch("sys.stderr", new_callable=io.StringIO):
            exit_code = timini_cli.main()
        self.assertEqual(exit_code, 2)


if __name__ == "__main__":
    unittest.main()
