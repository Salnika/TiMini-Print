import { layoutReceipt, roundHalfEven, type DrawOp, type LayoutFont } from '../layout';

const WIDTH = 384;

/**
 * Monospace font: every character advances 0.6 em; capitals, digits and ascenders rise 0.7 em,
 * other letters 0.5 em, descenders drop 0.2 em. At 18 px (the size 35 digits fit in 384 dots),
 * rows with the "Hgjpq" sample span 17 px of ink: 19 px with the default spacing.
 */
function fakeFont(size: number): LayoutFont {
  return {
    size,
    advance: (text) => Array.from(text).length * size * 0.6,
    inkBounds: (text) => ({
      top: /[A-Z0-9bdfhklt#É]/.test(text) ? -0.7 * size : -0.5 * size,
      bottom: /[gjpqy,]/.test(text) ? 0.2 * size : 0,
    }),
  };
}

function layout(text: string, lineSpacing?: number) {
  return layoutReceipt(text, fakeFont, { width: WIDTH, lineSpacing });
}

function texts(ops: DrawOp[]) {
  return ops.flatMap((op) => (op.kind === 'text' ? [op] : []));
}

function rects(ops: DrawOp[]) {
  return ops.flatMap((op) => (op.kind === 'rect' ? [op] : []));
}

describe('receipt layout', () => {
  test('sizes the font so that 35 digits fill the width', () => {
    expect(texts(layout('Total').ops)).toEqual([{ kind: 'text', text: 'Total', x: 0, baseline: 13, size: 18 }]);
    expect(layout('Total').height).toBe(19);
  });

  test('titles are twice as large, strong text half again', () => {
    expect(texts(layout('# Titre').ops)[0].size).toBe(36);
    expect(texts(layout('**TOTAL**').ops)[0].size).toBe(27);
  });

  test('centers, right-aligns and puts columns at both edges', () => {
    expect(texts(layout('^ ab').ops)[0].x).toBe(Math.floor((WIDTH - 21) / 2));
    expect(texts(layout('> ab').ops)[0].x).toBe(WIDTH - 21);
    const [label, value] = texts(layout('Café | 12').ops);
    expect([label.text, label.x, value.text, value.x]).toEqual(['Café', 0, '12', WIDTH - 21]);
    expect(label.baseline).toBe(value.baseline);
  });

  test('wraps long lines at spaces, within the width', () => {
    const rows = texts(layout('Appeler le plombier pour la fuite sous l’évier de la cuisine').ops);
    expect(rows.map((row) => row.text)).toEqual(['Appeler le plombier pour la fuite', 'sous l’évier de la cuisine']);
    expect(rows.every((row) => Math.floor(row.text.length * 10.8) <= WIDTH)).toBe(true);
    expect(rows[1].baseline - rows[0].baseline).toBe(19);
  });

  test('a label too long for its column continues under the value', () => {
    const rows = texts(layout('Salade composée au chèvre chaud, miel et noix | 12,50').ops);
    expect(rows.map((row) => row.text)).toEqual(['Salade composée au chèvre', '12,50', 'chaud, miel et noix']);
    expect(rows[1].x).toBe(WIDTH - 54);
  });

  test('a blank line is half a row and trailing blank lines are dropped', () => {
    expect(layout('a\n\nb').height).toBe(19 + 9 + 19);
    expect(layout('a\n\n\n').height).toBe(layout('a').height);
  });

  test('rules span the width, thick rules have two bars', () => {
    expect(layout('---')).toEqual({ width: WIDTH, height: 6, ops: [{ kind: 'rect', x: 0, y: 2, width: WIDTH, height: 2 }] });
    expect(rects(layout('===').ops).map((rect) => rect.y)).toEqual([2, 6]);
    expect(layout('===').height).toBe(10);
  });

  test('boxes and spaces are measured in millimeters at 200 dpi', () => {
    const box = layout('[box 10]');
    expect(box.height).toBe(79 + 2);
    expect(rects(box.ops)).toEqual([
      { kind: 'rect', x: 0, y: 0, width: WIDTH, height: 2 },
      { kind: 'rect', x: 0, y: 77, width: WIDTH, height: 2 },
      { kind: 'rect', x: 0, y: 0, width: 2, height: 79 },
      { kind: 'rect', x: WIDTH - 2, y: 0, width: 2, height: 79 },
    ]);
    expect(layout('[box 0]').height).toBe(236 + 2);
    expect(layout('a\n[space 10]').height).toBe(19 + 79);
  });

  test('a fill-in line runs from after its label to the right edge', () => {
    const fill = layout('Échéance : ___');
    const [label] = texts(fill.ops);
    const [line] = rects(fill.ops);
    expect(fill.height).toBe(55);
    expect(line).toEqual({ kind: 'rect', x: 118, y: 51, width: WIDTH - 118, height: 2 });
    expect([label.text, label.x, label.baseline]).toEqual(['Échéance :', 0, 49]);
  });

  test('line spacing is added under every text row', () => {
    expect(layout('a\nb', 6).height - layout('a\nb', 0).height).toBe(12);
  });

  test('tabs become four spaces', () => {
    expect(texts(layout('\tx').ops)[0].text).toBe('    x');
  });
});

describe('roundHalfEven', () => {
  test.each([
    [22.5, 22],
    [23.5, 24],
    [2.4, 2],
    [2.6, 3],
    [78.74, 79],
  ])('%d', (value, rounded) => {
    expect(roundHalfEven(value)).toBe(rounded);
  });
});
