from __future__ import annotations

import unittest

from timiniprint.rendering.converters.pdf import PdfConverter


class PdfPageSelectionTests(unittest.TestCase):
    def test_default_selection_uses_all_pages(self) -> None:
        converter = PdfConverter(page_selection=None)
        self.assertEqual(list(converter._select_page_indexes(4)), [0, 1, 2, 3])

    def test_explicit_selection_with_ranges_and_dedup(self) -> None:
        converter = PdfConverter(page_selection="1,3-4,2,3")
        self.assertEqual(list(converter._select_page_indexes(5)), [0, 2, 3, 1])

    def test_invalid_page_token_raises(self) -> None:
        converter = PdfConverter(page_selection="1,foo")
        with self.assertRaises(ValueError):
            converter._select_page_indexes(5)

    def test_out_of_range_page_raises(self) -> None:
        converter = PdfConverter(page_selection="1,9")
        with self.assertRaises(ValueError):
            converter._select_page_indexes(5)


if __name__ == "__main__":
    unittest.main()
