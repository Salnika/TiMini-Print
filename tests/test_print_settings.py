from __future__ import annotations

import tempfile
import unittest
import warnings
from pathlib import Path

from timiniprint.devices import PrinterModelRegistry
from timiniprint.printing import PrintJobBuilder, PrintSettings
from timiniprint.protocol.commands import make_packet


def _x6h():
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return PrinterModelRegistry.load().get("X6h")


class PrintSettingsOverrideTests(unittest.TestCase):
    def test_speed_and_energy_override_the_model_profile(self) -> None:
        model = _x6h()
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "ticket.txt"
            path.write_text("Bonjour", encoding="utf-8")
            default = PrintJobBuilder(model, PrintSettings()).build_from_file(str(path))
            tuned = PrintJobBuilder(model, PrintSettings(print_speed=25, energy=6000)).build_from_file(str(path))

        def speed(value: int) -> bytes:
            return make_packet(0xBD, bytes([value]), False)

        def energy(value: int) -> bytes:
            return make_packet(0xAF, value.to_bytes(2, "little"), False)

        self.assertIn(speed(model.text_print_speed), default)
        self.assertIn(energy(model.text_energy), default)
        self.assertIn(speed(25), tuned)
        self.assertIn(energy(6000), tuned)
        self.assertNotIn(energy(model.text_energy), tuned)


if __name__ == "__main__":
    unittest.main()
