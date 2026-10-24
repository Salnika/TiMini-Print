from __future__ import annotations

import unittest

from PIL import Image, ImageOps

from timiniprint.rendering.converters.receipt import ReceiptConverter, ReceiptLine, parse_receipt_line
from timiniprint.rendering.fonts import find_receipt_font, split_face_index

WIDTH = 384


def _render(text: str, line_spacing: int = 2) -> Image.Image:
    return ReceiptConverter(line_spacing=line_spacing)._render_text_image(text, WIDTH)


def _ink_box(img: Image.Image):
    return ImageOps.invert(img.convert("L")).getbbox()


class ReceiptMarkupParsingTests(unittest.TestCase):
    def test_parses_each_markup(self) -> None:
        cases = {
            "# Café du Coin": ReceiptLine("title", "Café du Coin", align="center"),
            "^ 12 rue de la Paix": ReceiptLine("text", "12 rue de la Paix", align="center"),
            "> Ticket 123": ReceiptLine("text", "Ticket 123", align="right"),
            "2 x Café | 3,00 €": ReceiptLine("text", "2 x Café", "3,00 €"),
            "A | B | 1,00": ReceiptLine("text", "A | B", "1,00"),
            "**TOTAL | 25,00 €**": ReceiptLine("text", "TOTAL", "25,00 €", strong=True),
            "^ **Merci**": ReceiptLine("text", "Merci", align="center", strong=True),
            "---": ReceiptLine("rule"),
            "  -------  ": ReceiptLine("rule"),
            "===": ReceiptLine("rule", strong=True),
            "   ": ReceiptLine("blank"),
            "\\# pas un titre | ni des colonnes": ReceiptLine("text", "# pas un titre | ni des colonnes"),
            "#hashtag": ReceiptLine("text", "#hashtag"),
            "  indenté": ReceiptLine("text", "  indenté"),
            "[box]": ReceiptLine("box", height_mm=30),
            "[BOX 12]": ReceiptLine("box", height_mm=12),
            "[space]": ReceiptLine("space", height_mm=5),
            "[space 10]": ReceiptLine("space", height_mm=10),
            "Échéance : ___": ReceiptLine("fill", "Échéance :"),
            "______": ReceiptLine("fill", ""),
            "\\[box]": ReceiptLine("text", "[box]"),
            "# Titre ___": ReceiptLine("title", "Titre ___", align="center"),
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(parse_receipt_line(raw), expected)


@unittest.skipUnless(find_receipt_font(), "no TrueType font available for receipts")
class ReceiptRenderingTests(unittest.TestCase):
    def test_aligns_centered_right_and_column_text(self) -> None:
        left, _, right, _ = _ink_box(_render("^ Merci"))
        self.assertLessEqual(abs((left + right) / 2 - WIDTH / 2), 3)

        self.assertGreaterEqual(_ink_box(_render("> Ticket 123"))[2], WIDTH - 4)

        left, _, right, _ = _ink_box(_render("Croissant | 1,20"))
        self.assertLessEqual(left, 3)
        self.assertGreaterEqual(right, WIDTH - 4)

    def test_title_and_strong_text_are_larger(self) -> None:
        plain = _render("TOTAL").height
        self.assertGreaterEqual(_render("# TOTAL").height, plain * 1.6)
        self.assertGreaterEqual(_render("**TOTAL**").height, plain * 1.3)

    def test_rules_cross_the_whole_width(self) -> None:
        img = _render("---")
        rows = [img.crop((0, y, WIDTH, y + 1)) for y in range(img.height)]
        self.assertTrue(any(_ink_box(row) == (0, 0, WIDTH, 1) and row.getextrema() == (0, 0) for row in rows))

    def test_line_spacing_and_trailing_blank_lines(self) -> None:
        text = "un\ndeux\ntrois"
        self.assertEqual(_render(text, line_spacing=6).height - _render(text, line_spacing=0).height, 18)
        self.assertEqual(_render(text + "\n\n\n").height, _render(text).height)

    def test_box_is_an_empty_frame_of_the_given_height(self) -> None:
        img = _render("[box 10]", line_spacing=2)
        frame_height = round(10 * 200 / 25.4)

        self.assertEqual(img.height, frame_height + 2)
        self.assertEqual(img.crop((0, 0, WIDTH, 1)).getextrema(), (0, 0))
        self.assertEqual(img.crop((0, 0, 1, frame_height)).getextrema(), (0, 0))
        self.assertEqual(img.crop((10, 10, WIDTH - 10, frame_height - 10)).convert("L").getextrema(), (255, 255))

    def test_trailing_space_is_kept_unlike_blank_lines(self) -> None:
        text = _render("Fin").height

        self.assertEqual(_render("Fin\n[space 10]").height, text + round(10 * 200 / 25.4))
        self.assertEqual(_render("Fin\n\n\n").height, text)

    def test_fill_line_runs_from_the_label_to_the_edge(self) -> None:
        img = _render("Échéance : ___")
        bottom = max(y for y in range(img.height) if img.crop((0, y, WIDTH, y + 1)).getextrema()[0] == 0)
        line = img.crop((0, bottom, WIDTH, bottom + 1))
        left, _, right, _ = _ink_box(line)

        self.assertGreater(left, 40)
        self.assertEqual(right, WIDTH)
        self.assertGreaterEqual(img.height, round(7 * 200 / 25.4))

    def test_long_label_wraps_below_its_value(self) -> None:
        single = _render("Salade | 12,50").height
        img = _render("Salade composée au chèvre chaud, miel de lavande et noix | 12,50")

        self.assertGreater(img.height, single * 1.5)
        top_row = img.crop((0, 0, WIDTH, single))
        self.assertGreaterEqual(_ink_box(top_row)[2], WIDTH - 4)


class FontFaceIndexTests(unittest.TestCase):
    def test_split_face_index(self) -> None:
        self.assertEqual(split_face_index("/System/Library/Fonts/Helvetica.ttc#1"), ("/System/Library/Fonts/Helvetica.ttc", 1))
        self.assertEqual(split_face_index("/fonts/Mono.ttf"), ("/fonts/Mono.ttf", 0))
        self.assertEqual(split_face_index("/fonts/odd#name.ttf"), ("/fonts/odd#name.ttf", 0))


if __name__ == "__main__":
    unittest.main()
