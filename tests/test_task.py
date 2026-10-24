from __future__ import annotations

import unittest
from datetime import datetime

from timiniprint.app.task import build_task_markup
from timiniprint.rendering.converters.receipt import parse_receipt_line


class TaskCardTests(unittest.TestCase):
    def test_builds_the_task_markup(self) -> None:
        markup = build_task_markup("  Appeler\nle   plombier ", datetime(2026, 10, 21, 18, 2))

        self.assertEqual(
            markup.splitlines(),
            [
                "> Créée le 21/10/2026 à 18:02",
                "# Appeler le plombier",
                "---",
                "Échéance : ___",
                "",
                "Notes :",
                "[box 35]",
                "[space 10]",
            ],
        )

    def test_description_is_printed_as_written_under_the_title(self) -> None:
        description = "  # pas un titre\n\nPrix : 12 | 15 €\nSignature ___  "
        markup = build_task_markup("Plombier", datetime(2026, 10, 23, 9, 0), description=description)
        lines = markup.splitlines()

        start = lines.index("---") + 1
        described = lines[start : lines.index("Échéance : ___")]
        self.assertEqual(described, ["\\# pas un titre", "", "\\Prix : 12 | 15 €", "\\Signature ___", ""])
        self.assertEqual(
            [parse_receipt_line(line).text for line in described if line],
            ["# pas un titre", "Prix : 12 | 15 €", "Signature ___"],
        )
        self.assertTrue(all(parse_receipt_line(line).kind in ("text", "blank") for line in described))

    def test_blank_description_adds_nothing(self) -> None:
        created = datetime(2026, 10, 23, 9, 0)
        self.assertEqual(build_task_markup("A", created, description="  \n "), build_task_markup("A", created))

    def test_prints_a_given_due_date_and_box_height(self) -> None:
        markup = build_task_markup("Courses", datetime(2026, 1, 2, 3, 4), due="25/10", notes_height_mm=50)

        self.assertIn("Échéance : 25/10", markup.splitlines())
        self.assertIn("[box 50]", markup.splitlines())


if __name__ == "__main__":
    unittest.main()
