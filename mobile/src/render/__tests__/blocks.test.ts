import { blockLines, exampleTicket, isBlankBlock, newBlock, parseBlocks, ticketLines, type Block } from '../blocks';
import { fitFontSizes, layoutLines, type LayoutFont } from '../layout';
import { parseReceiptLine, splitLines } from '../markup';

const OPTIONS = { width: 384 };

/** Monospace font, as in the layout tests. */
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

describe('ticket blocks', () => {
  test('the example ticket gives the lines of the markup example', () => {
    const markup = [
      '# CAFÉ DU COIN',
      '^ 12 rue de la Paix, 75002 Paris',
      '---',
      '2 x Café expresso | 3,00 €',
      '1 x Croissant | 1,20 €',
      '===',
      '**TOTAL | 4,20 €**',
      '---',
      '^ Merci de votre visite !',
    ].join('\n');
    expect(ticketLines(exampleTicket())).toEqual(splitLines(markup).map(parseReceiptLine));
  });

  test('a text block keeps "|" and markup characters as typed, and its inner blank lines', () => {
    const block: Block = { id: 'a', kind: 'text', text: '  # a | b \n\n**c**\n\n', align: 'right', size: 'large' };
    expect(blockLines(block)).toEqual([
      { kind: 'text', text: '# a | b', value: null, align: 'right', strong: true, heightMm: null },
      { kind: 'blank', text: '', value: null, align: 'left', strong: false, heightMm: null },
      { kind: 'text', text: '**c**', value: null, align: 'right', strong: true, heightMm: null },
    ]);
  });

  test('titles keep their alignment', () => {
    const [line] = blockLines({ id: 'a', kind: 'text', text: 'Titre', align: 'left', size: 'title' });
    expect(line).toMatchObject({ kind: 'title', align: 'left', strong: false });
  });

  test('price blocks become columns, empty ones nothing', () => {
    expect(blockLines({ id: 'a', kind: 'columns', label: ' TOTAL ', value: ' 4,20 € ', large: true })).toEqual([
      { kind: 'text', text: 'TOTAL', value: '4,20 €', align: 'left', strong: true, heightMm: null },
    ]);
    expect(blockLines({ id: 'a', kind: 'columns', label: '', value: ' ', large: false })).toEqual([]);
  });

  test('only empty text and price blocks are blank', () => {
    expect(isBlankBlock({ id: 'a', kind: 'text', text: ' \n ', align: 'left', size: 'normal' })).toBe(true);
    expect(isBlankBlock(newBlock('columns'))).toBe(true);
    expect(isBlankBlock(newBlock('fill'))).toBe(false);
    expect(isBlankBlock(newBlock('rule'))).toBe(false);
  });

  test('blocks laid out one by one stack up to the whole ticket', () => {
    const blocks = [...exampleTicket(), newBlock('fill'), newBlock('box'), newBlock('space')];
    const whole = layoutLines(ticketLines(blocks), fakeFont, OPTIONS).height;
    const stacked = blocks.reduce((total, block) => total + layoutLines(blockLines(block), fakeFont, OPTIONS).height, 0);
    expect(stacked).toBe(whole);
  });

  test('new blocks get distinct ids', () => {
    expect(newBlock('text').id).not.toBe(newBlock('text').id);
  });

  test('stored blocks are checked before use', () => {
    const blocks = exampleTicket();
    expect(parseBlocks(JSON.parse(JSON.stringify(blocks)))).toEqual(blocks);
    expect(parseBlocks([{ id: 'a', kind: 'video' }])).toBeNull();
    expect(parseBlocks('# Titre')).toBeNull();
  });

  test('editor text sizes follow the layout fonts', () => {
    expect(fitFontSizes(fakeFont, OPTIONS)).toEqual({ normal: 18, strong: 27, title: 36 });
  });
});
