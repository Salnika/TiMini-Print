// Draws receipt layouts with Skia, in Helvetica Bold like the CLI on macOS. Glyphs and shapes are
// aliased, so the picture is already black and white and prints as previewed.
import { FontEdging, FontStyle, Skia, type SkFont, type SkImage, type SkTypeface } from '@shopify/react-native-skia';

import type { Raster } from '../protocol';
import {
  fitFontSizes,
  layoutLines,
  layoutReceipt,
  type FontSizes,
  type LayoutFont,
  type LayoutOptions,
  type ReceiptLayout,
} from './layout';
import type { ReceiptLine } from './markup';

/** Helvetica ships with iOS; elsewhere, the system's sans-serif. */
const FONT_FAMILIES = ['Helvetica', 'sans-serif'];

export interface RenderedReceipt {
  /** 1-bit pixels for the printer. */
  raster: Raster;
  /** The same picture, for the preview. */
  image: SkImage;
}

class SkiaLayoutFont implements LayoutFont {
  readonly font: SkFont;
  private readonly advances = new Map<string, number>();

  constructor(
    typeface: SkTypeface | undefined,
    readonly size: number,
  ) {
    this.font = Skia.Font(typeface, size);
    this.font.setEdging(FontEdging.Alias);
  }

  advance(text: string): number {
    let total = 0;
    for (const char of text) {
      total += this.charAdvance(char);
    }
    return total;
  }

  inkBounds(text: string): { top: number; bottom: number } {
    const bounds = this.font.measureText(text);
    return { top: bounds.y, bottom: bounds.y + bounds.height };
  }

  private charAdvance(char: string): number {
    let advance = this.advances.get(char);
    if (advance === undefined) {
      advance = this.font.getGlyphWidths(this.font.getGlyphIDs(char)).reduce((sum, width) => sum + width, 0);
      this.advances.set(char, advance);
    }
    return advance;
  }
}

let typeface: SkTypeface | undefined;
const fonts = new Map<number, SkiaLayoutFont>();

function receiptTypeface(): SkTypeface | undefined {
  if (!typeface) {
    const manager = Skia.FontMgr.System();
    typeface = FONT_FAMILIES.map((family) => manager.matchFamilyStyle(family, FontStyle.Bold)).find(Boolean);
  }
  return typeface;
}

function fontAtSize(size: number): SkiaLayoutFont {
  let font = fonts.get(size);
  if (!font) {
    font = new SkiaLayoutFont(receiptTypeface(), size);
    fonts.set(size, font);
  }
  return font;
}

export function renderReceipt(text: string, options: LayoutOptions): RenderedReceipt {
  return paint(layoutReceipt(text, fontAtSize, options));
}

export function renderLines(lines: ReceiptLine[], options: LayoutOptions): RenderedReceipt {
  return paint(layoutLines(lines, fontAtSize, options));
}

export function receiptFontSizes(options: LayoutOptions): FontSizes {
  return fitFontSizes(fontAtSize, options);
}

function paint(layout: ReceiptLayout): RenderedReceipt {
  const surface = Skia.Surface.Make(layout.width, layout.height);
  if (!surface) {
    throw new Error(`Impossible de dessiner un ticket de ${layout.width} × ${layout.height} points`);
  }
  const canvas = surface.getCanvas();
  canvas.clear(Skia.Color('white'));
  const ink = Skia.Paint();
  ink.setColor(Skia.Color('black'));
  ink.setAntiAlias(false);
  for (const op of layout.ops) {
    if (op.kind === 'rect') {
      canvas.drawRect(Skia.XYWHRect(op.x, op.y, op.width, op.height), ink);
    } else {
      canvas.drawText(op.text, op.x, op.baseline, ink, fontAtSize(op.size).font);
    }
  }
  surface.flush();
  const image = surface.makeImageSnapshot();
  const rgba = image.readPixels();
  surface.dispose();
  if (!(rgba instanceof Uint8Array)) {
    throw new Error('Impossible de lire les pixels du ticket');
  }
  const pixels = new Uint8Array(layout.width * layout.height);
  for (let i = 0; i < pixels.length; i++) {
    pixels[i] = rgba[i * 4] < 128 ? 1 : 0;
  }
  return { raster: { width: layout.width, pixels }, image };
}
