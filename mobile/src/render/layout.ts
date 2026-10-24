// Port of ReceiptConverter (timiniprint/rendering/converters/receipt.py) and the text helpers it
// inherits (text.py): the same rows, sizes and positions, measured with any font so that the
// layout can be tested without a renderer. Rows are packed to their ink height plus the line
// spacing, a blank line is half a row and trailing blank lines are dropped.
import { DEFAULT_BOX_HEIGHT_MM, DEFAULT_SPACE_HEIGHT_MM, parseReceiptLine, splitLines, type Align, type ReceiptLine } from './markup';

export const DEFAULT_LINE_SPACING = 2;
export const DEFAULT_DPI = 200;
const TITLE_SCALE = 2;
const STRONG_SCALE = 1.5;
const RULE_THICKNESS = 2;
/** Room to write by hand above a fill-in line. */
const FILL_ROW_HEIGHT_MM = 7;
/** 35 digits on the X6h's 384 dots, the default size of the CLI. */
const COLUMNS_PER_WIDTH = 35 / 384;
/** Proportional fonts are sized so that this many digits fill a line (prices align on digits). */
const REFERENCE_DIGITS = '0123456789';
const METRICS_SAMPLE = 'Hgjpq';
const MIN_FONT_SIZE = 6;
const MAX_FONT_SIZE = 80;

/** A font at one size. Ink bounds are relative to the baseline, y pointing down. */
export interface LayoutFont {
  readonly size: number;
  /** Advance width of the text. */
  advance(text: string): number;
  inkBounds(text: string): { top: number; bottom: number };
}

export type FontAtSize = (size: number) => LayoutFont;

export type DrawOp =
  | { kind: 'text'; text: string; x: number; baseline: number; size: number }
  | { kind: 'rect'; x: number; y: number; width: number; height: number };

export interface ReceiptLayout {
  width: number;
  height: number;
  ops: DrawOp[];
}

export interface LayoutOptions {
  /** Printable width in dots. */
  width: number;
  /** Digits per line (default: 35 on 384 dots). */
  columns?: number;
  /** Pixels between rows. */
  lineSpacing?: number;
  dpi?: number;
}

interface Row {
  height: number;
  paint: ((y: number) => DrawOp[]) | null;
}

/** Python's round(): halves go to the even neighbour. */
export function roundHalfEven(value: number): number {
  const floor = Math.floor(value);
  const fraction = value - floor;
  if (fraction !== 0.5) {
    return Math.round(value);
  }
  return floor % 2 === 0 ? floor : floor + 1;
}

export function layoutReceipt(text: string, fontAtSize: FontAtSize, options: LayoutOptions): ReceiptLayout {
  return layoutLines(splitLines(text.replace(/\t/g, '    ')).map(parseReceiptLine), fontAtSize, options);
}

/** Lays out lines already parsed, or built by the ticket editor. */
export function layoutLines(lines: ReceiptLine[], fontAtSize: FontAtSize, options: LayoutOptions): ReceiptLayout {
  return new ReceiptLayouter(fontAtSize, options).layout(lines);
}

export interface FontSizes {
  normal: number;
  strong: number;
  title: number;
}

/** Text sizes in dots for these options: what the editor shows while typing. */
export function fitFontSizes(fontAtSize: FontAtSize, options: LayoutOptions): FontSizes {
  const fonts = new ReceiptLayouter(fontAtSize, options).fonts();
  return { normal: fonts.normal.size, strong: fonts.strong.size, title: fonts.title.size };
}

class ReceiptLayouter {
  private readonly width: number;
  private readonly columns: number;
  private readonly spacing: number;
  private readonly dpi: number;

  constructor(
    private readonly fontAtSize: FontAtSize,
    options: LayoutOptions,
  ) {
    this.width = options.width;
    this.columns =
      options.columns === undefined
        ? Math.max(1, roundHalfEven(this.width * COLUMNS_PER_WIDTH))
        : Math.max(1, Math.trunc(options.columns));
    this.spacing = Math.max(0, options.lineSpacing ?? DEFAULT_LINE_SPACING);
    this.dpi = options.dpi ?? DEFAULT_DPI;
  }

  fonts(): { normal: LayoutFont; strong: LayoutFont; title: LayoutFont } {
    const normal = this.fitFont(referenceText(this.columns));
    return {
      normal,
      strong: this.fontAtSize(roundHalfEven(normal.size * STRONG_SCALE)),
      title: this.fontAtSize(roundHalfEven(normal.size * TITLE_SCALE)),
    };
  }

  layout(input: ReceiptLine[]): ReceiptLayout {
    const { normal, strong, title } = this.fonts();
    const lines = [...input];
    while (lines.length > 0 && lines[lines.length - 1].kind === 'blank') {
      lines.pop();
    }
    const ops: DrawOp[] = [];
    let y = 0;
    for (const row of lines.flatMap((line) => this.lineRows(line, normal, strong, title))) {
      if (row.paint) {
        ops.push(...row.paint(y));
      }
      y += row.height;
    }
    return { width: this.width, height: Math.max(1, y), ops };
  }

  /** The largest size at which the reference digits fit the width. */
  private fitFont(reference: string): LayoutFont {
    let low = MIN_FONT_SIZE;
    let high = MAX_FONT_SIZE;
    let best: LayoutFont | null = null;
    while (low <= high) {
      const size = Math.floor((low + high) / 2);
      const font = this.fontAtSize(size);
      if (textWidth(font, reference || 'M') <= this.width) {
        best = font;
        low = size + 1;
      } else {
        high = size - 1;
      }
    }
    return best ?? this.fontAtSize(MIN_FONT_SIZE);
  }

  private lineRows(line: ReceiptLine, font: LayoutFont, strongFont: LayoutFont, titleFont: LayoutFont): Row[] {
    switch (line.kind) {
      case 'blank':
        return [{ height: Math.floor(this.textRow([], font).height / 2), paint: null }];
      case 'rule':
        return [this.ruleRow(line.strong)];
      // A zero height falls back to the default, as `or` does in Python.
      case 'box':
        return [this.boxRow(line.heightMm || DEFAULT_BOX_HEIGHT_MM)];
      case 'space':
        return [{ height: this.mmToPx(line.heightMm || DEFAULT_SPACE_HEIGHT_MM), paint: null }];
      case 'fill':
        return [this.fillRow(line.text, font)];
    }
    const lineFont = line.kind === 'title' ? titleFont : line.strong ? strongFont : font;
    if (line.value !== null) {
      return this.columnRows(line.text, line.value, lineFont);
    }
    return this.wrap(line.text, lineFont, this.width).map((part) => this.alignedRow(part, lineFont, line.align));
  }

  private columnRows(label: string, value: string, font: LayoutFont): Row[] {
    const valueWidth = textWidth(font, value);
    const labelWidth = this.width - valueWidth - textWidth(font, ' ');
    const valueX = this.width - valueWidth;
    if (!label || labelWidth < Math.floor(this.width / 4)) {
      // No room beside the value: label rows first, value alone and right-aligned.
      const rows = this.wrap(label, font, this.width).map((part) => this.alignedRow(part, font, 'left'));
      return [...rows, this.textRow([[valueX, value]], font)];
    }
    const first = this.wrap(label, font, labelWidth)[0];
    const rest = label.slice(first.length).trim();
    return [
      this.textRow([[0, first], [valueX, value]], font),
      ...this.wrap(rest, font, this.width).map((part) => this.alignedRow(part, font, 'left')),
    ];
  }

  private alignedRow(text: string, font: LayoutFont, align: Align): Row {
    const width = textWidth(font, text);
    let x = 0;
    if (align === 'center') {
      x = Math.floor((this.width - width) / 2);
    } else if (align === 'right') {
      x = this.width - width;
    }
    return this.textRow([[Math.max(0, x), text]], font);
  }

  /** Pieces of one row, packed from the top of the ink to the bottom of the descenders. */
  private textRow(items: [number, string][], font: LayoutFont): Row {
    let { top, bottom } = inkBounds(font, METRICS_SAMPLE);
    for (const [, text] of items) {
      if (text.trim()) {
        const bounds = inkBounds(font, text);
        top = Math.min(top, bounds.top);
        bottom = Math.max(bottom, bounds.bottom);
      }
    }
    return {
      height: bottom - top + this.spacing,
      paint: (y) => items.map(([x, text]) => ({ kind: 'text', text, x, baseline: y - top, size: font.size })),
    };
  }

  private ruleRow(thick: boolean): Row {
    const padding = Math.max(2, this.spacing);
    const bars = thick ? 2 : 1;
    return {
      height: 2 * padding + (2 * bars - 1) * RULE_THICKNESS,
      paint: (y) =>
        Array.from({ length: bars }, (_, bar) => ({
          kind: 'rect',
          x: 0,
          y: y + padding + bar * 2 * RULE_THICKNESS,
          width: this.width,
          height: RULE_THICKNESS,
        })),
    };
  }

  private boxRow(heightMm: number): Row {
    const height = this.mmToPx(heightMm);
    const edge = RULE_THICKNESS;
    return {
      height: height + this.spacing,
      paint: (y) => [
        { kind: 'rect', x: 0, y, width: this.width, height: edge },
        { kind: 'rect', x: 0, y: y + height - edge, width: this.width, height: edge },
        { kind: 'rect', x: 0, y, width: edge, height },
        { kind: 'rect', x: this.width - edge, y, width: edge, height },
      ],
    };
  }

  /** Label, then a line to write on up to the right edge, with room above for handwriting. */
  private fillRow(label: string, font: LayoutFont): Row {
    const height = Math.max(this.mmToPx(FILL_ROW_HEIGHT_MM), this.textRow([], font).height);
    const lineX = label ? textWidth(font, `${label} `) : 0;
    return {
      height,
      paint: (y) => {
        const lineTop = y + height - this.spacing - RULE_THICKNESS;
        const line: DrawOp = { kind: 'rect', x: lineX, y: lineTop, width: this.width - lineX, height: RULE_THICKNESS };
        return label ? [{ kind: 'text', text: label, x: 0, baseline: lineTop - 2, size: font.size }, line] : [line];
      },
    };
  }

  private wrap(text: string, font: LayoutFont, width: number): string[] {
    return text ? wrapLine(text, font, width) : [];
  }

  private mmToPx(mm: number): number {
    return Math.max(1, roundHalfEven((mm * this.dpi) / 25.4));
  }
}

function referenceText(columns: number): string {
  const repeats = Math.floor(columns / REFERENCE_DIGITS.length) + 1;
  return REFERENCE_DIGITS.repeat(repeats).slice(0, Math.max(1, columns));
}

/** Whole pixels, as Python's int(font.getlength(text)). */
function textWidth(font: LayoutFont, text: string): number {
  return Math.floor(font.advance(text));
}

function inkBounds(font: LayoutFont, text: string): { top: number; bottom: number } {
  const bounds = font.inkBounds(text);
  return { top: Math.floor(bounds.top), bottom: Math.ceil(bounds.bottom) };
}

/** Breaks a line to the width, at the last space that fits, or mid-word when none does. */
function wrapLine(line: string, font: LayoutFont, width: number): string[] {
  if (textWidth(font, line) <= width) {
    return [line];
  }
  const lines: string[] = [];
  let remaining = Array.from(line);
  while (remaining.length > 0) {
    const text = remaining.join('');
    if (textWidth(font, text) <= width) {
      lines.push(text);
      break;
    }
    const cut = fittingLength(remaining, font, width);
    if (cut <= 0) {
      lines.push(remaining[0]);
      remaining = remaining.slice(1);
      continue;
    }
    const slice = remaining.slice(0, cut);
    const splitAt = slice.lastIndexOf(' ');
    if (splitAt > 0) {
      lines.push(slice.slice(0, splitAt).join(''));
      remaining = remaining.slice(splitAt + 1);
      continue;
    }
    lines.push(slice.join(''));
    remaining = remaining.slice(cut);
  }
  return lines;
}

/** Number of leading characters that fit the width. */
function fittingLength(chars: string[], font: LayoutFont, width: number): number {
  let low = 1;
  let high = chars.length;
  let best = 0;
  while (low <= high) {
    const mid = Math.floor((low + high) / 2);
    if (textWidth(font, chars.slice(0, mid).join('')) <= width) {
      best = mid;
      low = mid + 1;
    } else {
      high = mid - 1;
    }
  }
  return best;
}
