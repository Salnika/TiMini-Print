// Same parsing and task card markup as the Python code. The fixtures come from
// tools/export_fixtures.py; regenerate them with `python3 tools/export_fixtures.py`.
import fixtures from './fixtures/markup.json';
import { parseReceiptLine, splitLines } from '../markup';
import { buildTaskMarkup } from '../task';

describe('receipt markup', () => {
  test.each(fixtures.markup)('$raw', (item) => {
    expect(parseReceiptLine(item.raw)).toEqual({
      kind: item.kind,
      text: item.text,
      value: item.value,
      align: item.align,
      strong: item.strong,
      heightMm: item.height_mm,
    });
  });
});

describe('task cards', () => {
  test.each(fixtures.tasks)('$title', (item) => {
    const [year, month, day, hours, minutes] = item.created.split(/[-T:]/).map(Number);
    const markup = buildTaskMarkup({
      title: item.title,
      created: new Date(year, month - 1, day, hours, minutes),
      due: item.due,
      notesHeightMm: item.notes_height_mm,
      description: item.description,
    });
    expect(markup).toBe(item.markup);
  });
});

describe('splitLines', () => {
  test.each([
    { text: '', lines: [] },
    { text: 'a', lines: ['a'] },
    { text: 'a\n', lines: ['a'] },
    { text: 'a\n\n', lines: ['a', ''] },
    { text: '\n', lines: [''] },
    { text: 'a\r\nb\rc', lines: ['a', 'b', 'c'] },
  ])('$text', ({ text, lines }) => {
    expect(splitLines(text)).toEqual(lines);
  });
});
