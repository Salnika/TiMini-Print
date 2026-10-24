from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from typing import Optional
from unittest.mock import patch

from PIL import Image

from timiniprint.app import cli as timini_cli
from timiniprint.app.config import CONFIG_ENV_VAR, load_config
from timiniprint.app.server import PrintServerClient
from timiniprint.devices import DeviceResolver
from timiniprint.transport.bluetooth.types import DeviceInfo, DeviceTransport


def _parse(argv: list[str], config: Optional[dict] = None):
    with tempfile.TemporaryDirectory() as tmp_dir:
        config_path = Path(tmp_dir) / "config.json"
        if config is not None:
            config_path.write_text(json.dumps(config), encoding="utf-8")
        with patch.dict(os.environ, {CONFIG_ENV_VAR: str(config_path)}), patch.object(
            sys, "argv", ["timiniprint.py", *argv]
        ):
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
                "--serial-open-delay-ms",
                "150",
                "--rtscts",
                "--xonxoff",
                "--text",
                "hello",
            ]
        )
        self.assertEqual(args.serial, "/dev/ttyUSB0")
        self.assertEqual(args.model, "A200")
        self.assertEqual(args.baud, 57600)
        self.assertEqual(args.chunk_size, 256)
        self.assertEqual(args.interval_ms, 3)
        self.assertEqual(args.serial_open_delay_ms, 150)
        self.assertTrue(args.rtscts)
        self.assertTrue(args.xonxoff)

    def test_validate_serial_options_requires_serial(self) -> None:
        args = _parse(["--rtscts", "--text", "hello"])
        with self.assertRaises(ValueError) as error:
            timini_cli._validate_serial_options(args)
        self.assertIn("require --serial", str(error.exception))

    def test_validate_serial_options_open_delay_range(self) -> None:
        args = _parse(
            [
                "--serial",
                "/dev/ttyUSB0",
                "--model",
                "A200",
                "--serial-open-delay-ms",
                "999999",
                "--text",
                "hello",
            ]
        )
        with self.assertRaises(ValueError) as error:
            timini_cli._validate_serial_options(args)
        self.assertIn("Serial open delay", str(error.exception))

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

    def test_config_values_are_defaults_and_flags_win(self) -> None:
        config = {"serial": "/dev/cu.X6h-AF97", "model": "X6h", "darkness": 4, "server_port": 9000}

        from_config = _parse(["--text", "hello"], config)
        overridden = _parse(["--darkness", "2", "--text", "hello"], config)

        self.assertEqual(from_config.serial, "/dev/cu.X6h-AF97")
        self.assertEqual(from_config.model, "X6h")
        self.assertEqual(from_config.darkness, 4)
        self.assertEqual(timini_cli._resolve_server_port(from_config), 9000)
        self.assertEqual(overridden.darkness, 2)

    def test_explicit_transport_replaces_the_configured_one(self) -> None:
        args = _parse(["--bluetooth", "X6h-AF97", "--text", "hello"], {"serial": "/dev/cu.X6h-AF97", "model": "X6h"})

        self.assertIsNone(args.serial)
        self.assertEqual(args.bluetooth, "X6h-AF97")
        self.assertEqual(args.model, "X6h")


class CliSetupAndServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.config_path = Path(self._tmp.name) / "config.json"
        for patcher in (
            patch.dict(os.environ, {CONFIG_ENV_VAR: str(self.config_path)}),
            patch.object(timini_cli, "emit_startup_warnings"),
            patch("sys.stdout", new_callable=io.StringIO),
            patch("sys.stderr", new_callable=io.StringIO),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        warning_filters = warnings.catch_warnings()
        warning_filters.__enter__()
        self.addCleanup(warning_filters.__exit__, None, None, None)
        warnings.simplefilter("ignore")

    def test_setup_saves_a_serial_printer_outside_macos(self) -> None:
        ports = ["/dev/ttyS0", "/dev/tty.X6h-AF97"]
        with patch.object(timini_cli, "IS_MACOS", False), patch.object(
            timini_cli, "_list_serial_ports", return_value=ports
        ):
            exit_code = timini_cli.main(["--setup", "--darkness", "4"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            load_config(self.config_path),
            {"serial": "/dev/tty.X6h-AF97", "model": "X6h", "darkness": 4},
        )

    def test_setup_uses_bluetooth_le_on_macos(self) -> None:
        printer = DeviceInfo(name="X6h-AF97", address="05E932A8-70C5-5934-1D52-6507D74429FF", transport=DeviceTransport.BLE)

        async def found(resolver, name_or_address, transport=None, model_no=None):
            return printer

        with patch.object(timini_cli, "IS_MACOS", True), patch.object(
            timini_cli, "_list_serial_ports", side_effect=AssertionError("serial ports are not used on macOS")
        ), patch.object(DeviceResolver, "resolve_printer_device", new=found):
            exit_code = timini_cli.main(["--setup", "--receipt"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(
            load_config(self.config_path),
            {"bluetooth": "05E932A8-70C5-5934-1D52-6507D74429FF", "model": "X6h", "receipt": True},
        )

    def test_setup_keeps_an_explicit_printer(self) -> None:
        with patch.object(timini_cli, "_detect_printer", side_effect=AssertionError("no detection expected")):
            exit_code = timini_cli.main(["--setup", "--serial", "/dev/ttyUSB0", "--model", "A200"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(load_config(self.config_path), {"serial": "/dev/ttyUSB0", "model": "A200"})

    def test_print_goes_through_the_server_for_the_same_printer(self) -> None:
        status = {"service": "timiniprint", "model": "X6h", "serial": "/dev/cu.X6h-AF97", "bluetooth": None}
        with patch.object(PrintServerClient, "status", return_value=status), patch.object(
            PrintServerClient, "submit", return_value={"ok": True, "bytes": 10, "seconds": 0.1}
        ) as submit, patch.object(timini_cli, "print_serial", side_effect=AssertionError("direct print")):
            exit_code = timini_cli.main(
                ["--serial", "/dev/cu.X6h-AF97", "--model", "X6h", "--darkness", "4", "--receipt", "--text", "Bonjour"]
            )

        self.assertEqual(exit_code, 0)
        request = submit.call_args.args[0]
        self.assertEqual((request.action, request.suffix, request.data), ("print", ".txt", b"Bonjour"))
        self.assertEqual(request.options["darkness"], 4)
        self.assertIs(request.options["receipt"], True)

    def test_print_is_direct_when_the_server_drives_another_printer(self) -> None:
        status = {"service": "timiniprint", "model": "X6h", "serial": "/dev/cu.other", "bluetooth": None}
        with patch.object(PrintServerClient, "status", return_value=status), patch.object(
            PrintServerClient, "submit"
        ) as submit, patch.object(timini_cli, "print_serial", return_value=0) as print_serial:
            exit_code = timini_cli.main(["--serial", "/dev/cu.X6h-AF97", "--model", "X6h", "--text", "Bonjour"])

        self.assertEqual(exit_code, 0)
        print_serial.assert_called_once()
        submit.assert_not_called()

    def test_no_server_flag_prints_directly(self) -> None:
        with patch.object(PrintServerClient, "status") as status, patch.object(
            timini_cli, "print_serial", return_value=0
        ) as print_serial:
            exit_code = timini_cli.main(
                ["--no-server", "--serial", "/dev/cu.X6h-AF97", "--model", "X6h", "--text", "Bonjour"]
            )

        self.assertEqual(exit_code, 0)
        status.assert_not_called()
        print_serial.assert_called_once()

    def test_serve_requires_a_model(self) -> None:
        self.assertEqual(timini_cli.main(["--serve", "--serial", "/dev/cu.X6h-AF97"]), 2)
        self.assertIn("--serve needs the printer model", sys.stderr.getvalue())

    def test_stdin_text_is_printed_as_text(self) -> None:
        seen = {}

        def fake_print(args) -> int:
            seen.update(path=args.path, text=args.text, receipt=args.receipt)
            return 0

        with _stdin("# Bonjour\nCafé | 3,00\n".encode("utf-8")), patch.object(
            timini_cli, "print_serial", side_effect=fake_print
        ):
            exit_code = timini_cli.main(["-", "--no-server", "--serial", "/dev/x", "--model", "X6h", "--receipt"])

        self.assertEqual(exit_code, 0)
        self.assertEqual(seen, {"path": None, "text": "# Bonjour\nCafé | 3,00\n", "receipt": True})

    def test_stdin_pdf_goes_through_a_temporary_file(self) -> None:
        seen = {}

        def fake_print(args) -> int:
            seen["path"] = args.path
            with open(args.path, "rb") as handle:
                seen["data"] = handle.read()
            return 0

        with _stdin(b"%PDF-1.4 fake"), patch.object(timini_cli, "print_serial", side_effect=fake_print):
            exit_code = timini_cli.main(["-", "--no-server", "--serial", "/dev/x", "--model", "X6h"])

        self.assertEqual(exit_code, 0)
        self.assertTrue(seen["path"].endswith(".pdf"))
        self.assertEqual(seen["data"], b"%PDF-1.4 fake")
        self.assertFalse(os.path.exists(seen["path"]))

    def test_empty_stdin_is_an_error(self) -> None:
        with _stdin(b""):
            exit_code = timini_cli.main(["-", "--no-server", "--serial", "/dev/x", "--model", "X6h"])

        self.assertEqual(exit_code, 2)
        self.assertIn("Nothing to print", sys.stderr.getvalue())

    def test_print_speed_and_energy_are_validated_and_sent(self) -> None:
        preview = str(Path(self._tmp.name) / "ticket.png")
        bad_speed = timini_cli.main(["--model", "X6h", "--print-speed", "0", "--text", "x", "--preview", preview])
        self.assertEqual(bad_speed, 2)
        self.assertIn("Print speed must be between 1 and 255", sys.stderr.getvalue())

        status = {"service": "timiniprint", "model": "X6h", "serial": None, "bluetooth": None}
        with patch.object(PrintServerClient, "status", return_value=status), patch.object(
            PrintServerClient, "submit", return_value={"ok": True, "bytes": 1, "seconds": 0.1}
        ) as submit:
            exit_code = timini_cli.main(["--model", "X6h", "--print-speed", "20", "--energy", "6000", "--text", "x"])

        self.assertEqual(exit_code, 0)
        options = submit.call_args.args[0].options
        self.assertEqual((options["print_speed"], options["energy"]), (20, 6000))

    def test_task_prints_as_receipt_text(self) -> None:
        status = {"service": "timiniprint", "model": "X6h", "serial": None, "bluetooth": None}
        with patch.object(PrintServerClient, "status", return_value=status), patch.object(
            PrintServerClient, "submit", return_value={"ok": True, "bytes": 1, "seconds": 0.1}
        ) as submit:
            exit_code = timini_cli.main(["--model", "X6h", "--task", "Appeler le plombier", "--due", "vendredi"])

        self.assertEqual(exit_code, 0)
        request = submit.call_args.args[0]
        self.assertIs(request.options["receipt"], True)
        lines = request.data.decode("utf-8").splitlines()
        self.assertIn("# Appeler le plombier", lines)
        self.assertIn("Échéance : vendredi", lines)

    def test_task_description_from_option_or_stdin(self) -> None:
        status = {"service": "timiniprint", "model": "X6h", "serial": None, "bluetooth": None}
        with patch.object(PrintServerClient, "status", return_value=status), patch.object(
            PrintServerClient, "submit", return_value={"ok": True, "bytes": 1, "seconds": 0.1}
        ) as submit:
            timini_cli.main(["--model", "X6h", "--task", "Plombier", "-d", "Fuite sous l'évier"])
            with _stdin("Ligne 1\nLigne 2\n".encode("utf-8")):
                timini_cli.main(["--model", "X6h", "--task", "Plombier", "--description", "-"])

        first, second = (call.args[0].data.decode("utf-8").splitlines() for call in submit.call_args_list)
        self.assertIn("\\Fuite sous l'évier", first)
        self.assertIn("\\Ligne 1", second)
        self.assertIn("\\Ligne 2", second)

    def test_task_options_need_a_task_alone(self) -> None:
        self.assertEqual(timini_cli.main(["--model", "X6h", "--due", "demain", "--text", "x"]), 2)
        self.assertIn("require --task", sys.stderr.getvalue())
        self.assertEqual(timini_cli.main(["--model", "X6h", "-d", "détails", "--text", "x"]), 2)
        self.assertEqual(timini_cli.main(["--model", "X6h", "--task", "A", "--text", "B"]), 2)
        self.assertIn("either --task", sys.stderr.getvalue())

    def test_preview_saves_the_page_as_printed(self) -> None:
        preview = Path(self._tmp.name) / "ticket.png"

        exit_code = timini_cli.main(
            ["--model", "X6h", "--receipt", "--text", "# Café\nCroissant | 1,20", "--preview", str(preview)]
        )

        self.assertEqual(exit_code, 0)
        with Image.open(preview) as image:
            self.assertEqual(image.width, 384)
            self.assertGreater(image.height, 20)


def _stdin(data: bytes):
    return patch("sys.stdin", io.TextIOWrapper(io.BytesIO(data), encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
