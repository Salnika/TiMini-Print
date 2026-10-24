// Tickets as a list of blocks, for the visual editor. Each block becomes receipt lines laid out
// like the CLI's markup, without going through text: nothing typed needs escaping, and titles
// can be aligned like any text.
import { splitLines, type Align, type ReceiptLine } from './markup';

export type TextSize = 'normal' | 'large' | 'title';

export type Block =
  | { id: string; kind: 'text'; text: string; align: Align; size: TextSize }
  | { id: string; kind: 'columns'; label: string; value: string; large: boolean }
  | { id: string; kind: 'rule'; thick: boolean }
  | { id: string; kind: 'fill'; label: string }
  | { id: string; kind: 'box'; heightMm: number }
  | { id: string; kind: 'space'; heightMm: number };

export type BlockKind = Block['kind'];

const KINDS: BlockKind[] = ['text', 'columns', 'rule', 'fill', 'box', 'space'];

function receiptLine(kind: ReceiptLine['kind'], fields: Partial<ReceiptLine> = {}): ReceiptLine {
  return { kind, text: '', value: null, align: 'left', strong: false, heightMm: null, ...fields };
}

export function blockLines(block: Block): ReceiptLine[] {
  switch (block.kind) {
    case 'text': {
      const lines = splitLines(block.text).map((line) => line.trim());
      // Trailing blank lines would show in the editor but not on paper.
      while (lines.length > 0 && !lines[lines.length - 1]) {
        lines.pop();
      }
      return lines.map((text) =>
        text
          ? receiptLine(block.size === 'title' ? 'title' : 'text', { text, align: block.align, strong: block.size === 'large' })
          : receiptLine('blank'),
      );
    }
    case 'columns': {
      const label = block.label.trim();
      const value = block.value.trim();
      return label || value ? [receiptLine('text', { text: label, value, strong: block.large })] : [];
    }
    case 'rule':
      return [receiptLine('rule', { strong: block.thick })];
    case 'fill':
      return [receiptLine('fill', { text: block.label.trim() })];
    case 'box':
      return [receiptLine('box', { heightMm: block.heightMm })];
    case 'space':
      return [receiptLine('space', { heightMm: block.heightMm })];
  }
}

export function ticketLines(blocks: Block[]): ReceiptLine[] {
  return blocks.flatMap(blockLines);
}

/** A text or price block with nothing typed: dropped when the editor leaves it. */
export function isBlankBlock(block: Block): boolean {
  return (block.kind === 'text' || block.kind === 'columns') && blockLines(block).length === 0;
}

let lastId = 0;

export function newBlockId(): string {
  lastId += 1;
  return `${Date.now().toString(36)}-${lastId}`;
}

export function newBlock(kind: BlockKind): Block {
  const id = newBlockId();
  switch (kind) {
    case 'text':
      return { id, kind, text: '', align: 'left', size: 'normal' };
    case 'columns':
      return { id, kind, label: '', value: '', large: false };
    case 'rule':
      return { id, kind, thick: false };
    case 'fill':
      return { id, kind, label: '' };
    case 'box':
      return { id, kind, heightMm: 30 };
    case 'space':
      return { id, kind, heightMm: 10 };
  }
}

export function newTitleBlock(): Block {
  return { id: newBlockId(), kind: 'text', text: '', align: 'center', size: 'title' };
}

/** A block before it gets an id (Omit on each member of the union). */
type BlockContent = Block extends infer Member ? (Member extends Block ? Omit<Member, 'id'> : never) : never;

/** Fields to change in a block, merged into its latest state: fast typing never loses an edit. */
export type BlockChanges = Partial<BlockContent>;

export function applyChanges(block: Block, changes: BlockChanges): Block {
  return { ...block, ...changes } as Block;
}

const EXAMPLE: BlockContent[] = [
  { kind: 'text', text: 'CAFÉ DU COIN', align: 'center', size: 'title' },
  { kind: 'text', text: '12 rue de la Paix, 75002 Paris', align: 'center', size: 'normal' },
  { kind: 'rule', thick: false },
  { kind: 'columns', label: '2 x Café expresso', value: '3,00 €', large: false },
  { kind: 'columns', label: '1 x Croissant', value: '1,20 €', large: false },
  { kind: 'rule', thick: true },
  { kind: 'columns', label: 'TOTAL', value: '4,20 €', large: true },
  { kind: 'rule', thick: false },
  { kind: 'text', text: 'Merci de votre visite !', align: 'center', size: 'normal' },
];

export function exampleTicket(): Block[] {
  return EXAMPLE.map((block) => ({ ...block, id: newBlockId() }) as Block);
}

/** Blocks read back from storage, or null when they do not look like blocks. */
export function parseBlocks(value: unknown): Block[] | null {
  if (!Array.isArray(value)) {
    return null;
  }
  const valid = value.every(
    (item) => typeof item === 'object' && item !== null && typeof item.id === 'string' && KINDS.includes(item.kind),
  );
  return valid ? (value as Block[]) : null;
}
