"""Receipt text: a light line-based markup laid out tightly.

    # Title          centered, double size
    ^ text           centered
    > text           right-aligned
    Label | 3,00     label on the left, value on the right (split at the last "|")
    **text**         larger text, e.g. for the total (combines with ^, > and columns)
    ---  or  ===     thin or thick rule
    Due: ___         label and a line to write on, up to the right edge (3+ "_" at the end)
    [box 30]         empty frame to write in, 30 mm high (default 30)
    [space 10]       blank space, 10 mm high (default 5); unlike blank lines, kept at the end
    \\text           printed as is, without markup

Rows are packed to their ink height plus line_spacing pixels, a blank line is
half a row, and trailing blank lines are dropped.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

from .text import TextConverter
from ..fonts import find_receipt_font, load_font

DEFAULT_LINE_SPACING = 2
DEFAULT_DPI = 200
TITLE_SCALE = 2
STRONG_SCALE = 1.5
RULE_THICKNESS = 2
DEFAULT_BOX_HEIGHT_MM = 30
DEFAULT_SPACE_HEIGHT_MM = 5
# Room to write by hand above a fill-in line.
FILL_ROW_HEIGHT_MM = 7
# Proportional fonts are sized so that this many digits fill a line (prices align on digits).
REFERENCE_DIGITS = "0123456789"
_RULE_RE = re.compile(r"-{3,}|={3,}")
_BOX_RE = re.compile(r"\[box(?:\s+(\d+))?\]", re.IGNORECASE)
_SPACE_RE = re.compile(r"\[space(?:\s+(\d+))?\]", re.IGNORECASE)
_FILL_MARK = "___"
_METRICS_SAMPLE = "Hgjpq"

_Painter = Callable[[ImageDraw.ImageDraw, int], None]
_Row = Tuple[int, Optional[_Painter]]


@dataclass(frozen=True)
class ReceiptLine:
    kind: str  # "text", "title", "rule", "fill", "box", "space" or "blank"
    text: str = ""
    value: Optional[str] = None
    align: str = "left"
    strong: bool = False
    height_mm: Optional[int] = None


def parse_receipt_line(raw: str) -> ReceiptLine:
    line = raw.rstrip()
    stripped = line.strip()
    if not stripped:
        return ReceiptLine("blank")
    if line.startswith("\\"):
        return ReceiptLine("text", line[1:])
    if _RULE_RE.fullmatch(stripped):
        return ReceiptLine("rule", strong=stripped.startswith("="))
    box = _BOX_RE.fullmatch(stripped)
    if box:
        return ReceiptLine("box", height_mm=int(box.group(1) or DEFAULT_BOX_HEIGHT_MM))
    space = _SPACE_RE.fullmatch(stripped)
    if space:
        return ReceiptLine("space", height_mm=int(space.group(1) or DEFAULT_SPACE_HEIGHT_MM))
    if stripped.endswith(_FILL_MARK) and not stripped.startswith(("# ", "^ ", "> ")):
        return ReceiptLine("fill", stripped.rstrip("_").rstrip())
    if stripped.startswith("# "):
        return ReceiptLine("title", stripped[2:].strip(), align="center")
    align, text = "left", line
    if stripped.startswith("^ "):
        align, text = "center", stripped[2:].strip()
    elif stripped.startswith("> "):
        align, text = "right", stripped[2:].strip()
    strong = False
    marked = text.strip()
    if len(marked) > 4 and marked.startswith("**") and marked.endswith("**"):
        strong, text = True, marked[2:-2].strip()
    if align == "left" and "|" in text:
        label, _, value = text.rpartition("|")
        return ReceiptLine("text", label.strip(), value.strip(), strong=strong)
    return ReceiptLine("text", text, align=align, strong=strong)


class ReceiptConverter(TextConverter):
    def __init__(
        self,
        font_path: Optional[str] = None,
        columns: Optional[int] = None,
        wrap_lines: bool = True,
        line_spacing: Optional[int] = None,
        dpi: int = DEFAULT_DPI,
    ) -> None:
        super().__init__(font_path=font_path, columns=columns, wrap_lines=wrap_lines)
        self._line_spacing = DEFAULT_LINE_SPACING if line_spacing is None else max(0, line_spacing)
        self._dpi = dpi

    def _render_text_image(self, text: str, width: int) -> Image.Image:
        font_path = self._font_path or find_receipt_font()
        font = self._fit_truetype_font(font_path, width, self._reference_text(self._columns_for_width(width)))
        strong_font = _scaled_font(font_path, font, STRONG_SCALE)
        title_font = _scaled_font(font_path, font, TITLE_SCALE)
        lines = [parse_receipt_line(raw) for raw in text.splitlines()]
        while lines and lines[-1].kind == "blank":
            lines.pop()
        rows: List[_Row] = []
        for line in lines:
            rows.extend(self._line_rows(line, width, font, strong_font, title_font))
        img = Image.new("1", (width, max(1, sum(height for height, _ in rows))), 1)
        draw = ImageDraw.Draw(img)
        y = 0
        for height, paint in rows:
            if paint:
                paint(draw, y)
            y += height
        return img

    def _reference_text(self, columns: int) -> str:
        repeats = columns // len(REFERENCE_DIGITS) + 1
        return (REFERENCE_DIGITS * repeats)[: max(1, columns)]

    def _line_rows(
        self,
        line: ReceiptLine,
        width: int,
        font: ImageFont.FreeTypeFont,
        strong_font: ImageFont.FreeTypeFont,
        title_font: ImageFont.FreeTypeFont,
    ) -> List[_Row]:
        if line.kind == "blank":
            return [(self._text_row([], font)[0] // 2, None)]
        if line.kind == "rule":
            return [self._rule_row(width, thick=line.strong)]
        if line.kind == "box":
            return [self._box_row(width, line.height_mm or DEFAULT_BOX_HEIGHT_MM)]
        if line.kind == "space":
            return [(self._mm_to_px(line.height_mm or DEFAULT_SPACE_HEIGHT_MM), None)]
        if line.kind == "fill":
            return [self._fill_row(line.text, font, width)]
        if line.kind == "title":
            font = title_font
        elif line.strong:
            font = strong_font
        if line.value is not None:
            return self._column_rows(line.text, line.value, font, width)
        return [self._aligned_row(part, font, line.align, width) for part in self._wrap(line.text, font, width)]

    def _column_rows(self, label: str, value: str, font: ImageFont.FreeTypeFont, width: int) -> List[_Row]:
        value_width = self._text_width(font, value)
        label_width = width - value_width - self._text_width(font, " ")
        value_x = width - value_width
        if not label or label_width < width // 4:
            # No room beside the value: label rows first, value alone and right-aligned.
            rows = [self._aligned_row(part, font, "left", width) for part in self._wrap(label, font, width)]
            return rows + [self._text_row([(value_x, value)], font)]
        first = self._wrap(label, font, label_width)[0]
        rest = label[len(first) :].strip()
        rows = [self._text_row([(0, first), (value_x, value)], font)]
        rows.extend(self._aligned_row(part, font, "left", width) for part in self._wrap(rest, font, width))
        return rows

    def _wrap(self, text: str, font: ImageFont.FreeTypeFont, width: int) -> List[str]:
        if not text:
            return []
        return self._wrap_line_by_width(text, width, font, word_wrap=self._word_wrap)

    def _aligned_row(self, text: str, font: ImageFont.FreeTypeFont, align: str, width: int) -> _Row:
        text_width = self._text_width(font, text)
        if align == "center":
            x = (width - text_width) // 2
        elif align == "right":
            x = width - text_width
        else:
            x = 0
        return self._text_row([(max(0, x), text)], font)

    def _text_row(self, items: Sequence[Tuple[int, str]], font: ImageFont.FreeTypeFont) -> _Row:
        """Pieces of one row, packed from the top of the ink to the bottom of descenders."""
        _, top, _, bottom = font.getbbox(_METRICS_SAMPLE)
        for _, text in items:
            if text.strip():
                _, text_top, _, text_bottom = font.getbbox(text)
                top, bottom = min(top, text_top), max(bottom, text_bottom)

        def paint(draw: ImageDraw.ImageDraw, y: int) -> None:
            for x, text in items:
                draw.text((x, y - top), text, font=font, fill=0)

        return bottom - top + self._line_spacing, paint

    def _rule_row(self, width: int, thick: bool) -> _Row:
        padding = max(2, self._line_spacing)
        bars = 2 if thick else 1

        def paint(draw: ImageDraw.ImageDraw, y: int) -> None:
            for bar in range(bars):
                top = y + padding + bar * 2 * RULE_THICKNESS
                draw.rectangle([0, top, width - 1, top + RULE_THICKNESS - 1], fill=0)

        return 2 * padding + (2 * bars - 1) * RULE_THICKNESS, paint

    def _box_row(self, width: int, height_mm: int) -> _Row:
        height = self._mm_to_px(height_mm)

        def paint(draw: ImageDraw.ImageDraw, y: int) -> None:
            draw.rectangle([0, y, width - 1, y + height - 1], outline=0, width=RULE_THICKNESS)

        return height + self._line_spacing, paint

    def _fill_row(self, label: str, font: ImageFont.FreeTypeFont, width: int) -> _Row:
        """Label, then a line to write on up to the right edge, with room above for handwriting."""
        ascent, _ = font.getmetrics()
        height = max(self._mm_to_px(FILL_ROW_HEIGHT_MM), self._text_row([], font)[0])
        line_x = self._text_width(font, label + " ") if label else 0

        def paint(draw: ImageDraw.ImageDraw, y: int) -> None:
            line_top = y + height - self._line_spacing - RULE_THICKNESS
            if label:
                draw.text((0, line_top - 2 - ascent), label, font=font, fill=0)
            draw.rectangle([line_x, line_top, width - 1, line_top + RULE_THICKNESS - 1], fill=0)

        return height, paint

    def _mm_to_px(self, mm: float) -> int:
        return max(1, round(mm * self._dpi / 25.4))


def _scaled_font(font_path: Optional[str], font: ImageFont.FreeTypeFont, scale: float) -> ImageFont.FreeTypeFont:
    if not font_path:
        return font
    return load_font(font_path, round(font.size * scale))
