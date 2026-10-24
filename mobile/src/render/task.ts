// Port of timiniprint/app/task.py: a task card in receipt markup.
import { splitLines } from './markup';

export const CREATED_LABEL = 'Créée le';
export const DUE_LABEL = 'Échéance :';
export const NOTES_LABEL = 'Notes :';
export const DEFAULT_NOTES_HEIGHT_MM = 35;
/** Blank paper under the notes box, so tearing does not cut its bottom edge. */
const BOTTOM_MARGIN_MM = 10;

export interface Task {
  title: string;
  created: Date;
  /** Printed instead of the line to fill in. */
  due?: string | null;
  notesHeightMm?: number;
  /** Printed as written under the title. */
  description?: string | null;
}

export function buildTaskMarkup(task: Task): string {
  const title = task.title.split(/\s+/).filter(Boolean).join(' ');
  const dueLine = task.due ? `${DUE_LABEL} ${task.due}` : `${DUE_LABEL} ___`;
  const lines = [`> ${CREATED_LABEL} ${formatCreated(task.created)}`, `# ${title}`, '---'];
  const description = task.description?.trim();
  if (description) {
    lines.push(...literalLines(description), '');
  }
  lines.push(
    dueLine,
    '',
    NOTES_LABEL,
    `[box ${task.notesHeightMm ?? DEFAULT_NOTES_HEIGHT_MM}]`,
    `[space ${BOTTOM_MARGIN_MM}]`,
  );
  return lines.join('\n');
}

/** Escaped, so that "# …", "a | b" or "___" typed in a description print as written. */
function literalLines(text: string): string[] {
  return splitLines(text).map((line) => (line.trim() ? `\\${line.trim()}` : ''));
}

function formatCreated(date: Date): string {
  const pad = (value: number) => String(value).padStart(2, '0');
  const day = `${pad(date.getDate())}/${pad(date.getMonth() + 1)}/${date.getFullYear()}`;
  return `${day} à ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
