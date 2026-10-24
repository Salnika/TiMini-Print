// Port of parse_receipt_line (timiniprint/rendering/converters/receipt.py).
//
//   # Title          centered, double size
//   ^ text           centered
//   > text           right-aligned
//   Label | 3,00     label on the left, value on the right (split at the last "|")
//   **text**         larger text (combines with ^, > and columns)
//   ---  or  ===     thin or thick rule
//   Due: ___         label and a line to write on, up to the right edge
//   [box 30]         empty frame N mm high (default 30)
//   [space 10]       blank space N mm high (default 5), kept at the end
//   \text            printed as is, without markup

export const DEFAULT_BOX_HEIGHT_MM = 30;
export const DEFAULT_SPACE_HEIGHT_MM = 5;

export type ReceiptLineKind = 'text' | 'title' | 'rule' | 'fill' | 'box' | 'space' | 'blank';
export type Align = 'left' | 'center' | 'right';

export interface ReceiptLine {
  kind: ReceiptLineKind;
  text: string;
  /** Right-hand column of a `label | value` line. */
  value: string | null;
  align: Align;
  strong: boolean;
  heightMm: number | null;
}

const RULE_RE = /^(?:-{3,}|={3,})$/;
const BOX_RE = /^\[box(?:\s+(\d+))?\]$/i;
const SPACE_RE = /^\[space(?:\s+(\d+))?\]$/i;
const FILL_MARK = '___';
// The breaks of Python's str.splitlines(), minus the rare control separators: NEL and the
// Unicode line and paragraph separators are built from their code points.
const LINE_BREAK_RE = new RegExp(`\\r\\n|[\\n\\r\\v\\f${String.fromCharCode(0x85, 0x2028, 0x2029)}]`);

/** Like Python's str.splitlines(): no empty last line after a final line break. */
export function splitLines(text: string): string[] {
  if (text === '') {
    return [];
  }
  const lines = text.split(LINE_BREAK_RE);
  if (lines.length > 1 && lines[lines.length - 1] === '') {
    lines.pop();
  }
  return lines;
}

function receiptLine(kind: ReceiptLineKind, fields: Partial<ReceiptLine> = {}): ReceiptLine {
  return { kind, text: '', value: null, align: 'left', strong: false, heightMm: null, ...fields };
}

export function parseReceiptLine(raw: string): ReceiptLine {
  const line = raw.trimEnd();
  const stripped = line.trim();
  if (!stripped) {
    return receiptLine('blank');
  }
  if (line.startsWith('\\')) {
    return receiptLine('text', { text: line.slice(1) });
  }
  if (RULE_RE.test(stripped)) {
    return receiptLine('rule', { strong: stripped.startsWith('=') });
  }
  const box = BOX_RE.exec(stripped);
  if (box) {
    return receiptLine('box', { heightMm: Number(box[1] ?? DEFAULT_BOX_HEIGHT_MM) });
  }
  const space = SPACE_RE.exec(stripped);
  if (space) {
    return receiptLine('space', { heightMm: Number(space[1] ?? DEFAULT_SPACE_HEIGHT_MM) });
  }
  if (stripped.endsWith(FILL_MARK) && !['# ', '^ ', '> '].some((prefix) => stripped.startsWith(prefix))) {
    return receiptLine('fill', { text: stripped.replace(/_+$/, '').trimEnd() });
  }
  if (stripped.startsWith('# ')) {
    return receiptLine('title', { text: stripped.slice(2).trim(), align: 'center' });
  }
  let align: Align = 'left';
  let text = line;
  if (stripped.startsWith('^ ')) {
    align = 'center';
    text = stripped.slice(2).trim();
  } else if (stripped.startsWith('> ')) {
    align = 'right';
    text = stripped.slice(2).trim();
  }
  let strong = false;
  const marked = text.trim();
  if (Array.from(marked).length > 4 && marked.startsWith('**') && marked.endsWith('**')) {
    strong = true;
    text = marked.slice(2, -2).trim();
  }
  const bar = text.lastIndexOf('|');
  if (align === 'left' && bar >= 0) {
    return receiptLine('text', { text: text.slice(0, bar).trim(), value: text.slice(bar + 1).trim(), strong });
  }
  return receiptLine('text', { text, align, strong });
}
