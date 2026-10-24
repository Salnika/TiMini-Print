import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { DEFAULT_NOTES_HEIGHT_MM, type Task } from '../render';
import { loadJson, saveJson } from './storage';

const STORAGE_KEY = 'history';
const MAX_ENTRIES = 200;

/** A printed task card, kept to print it again as it was. */
export interface HistoryEntry {
  id: string;
  title: string;
  description: string;
  due: string;
  notesHeightMm: number;
  /** The creation date printed on the card. */
  createdAt: number;
  printedAt: number;
}

export function entryTask(entry: HistoryEntry): Task {
  return {
    title: entry.title,
    description: entry.description,
    due: entry.due,
    notesHeightMm: entry.notesHeightMm,
    created: new Date(entry.createdAt),
  };
}

interface HistoryContextValue {
  /** Most recently printed first. */
  entries: HistoryEntry[];
  record(task: Task): void;
  remove(id: string): void;
}

const HistoryContext = createContext<HistoryContextValue | null>(null);

export function HistoryProvider({ children }: { children: ReactNode }) {
  const [entries, setEntries] = useState<HistoryEntry[]>(() => loadJson<HistoryEntry[]>(STORAGE_KEY, []));
  useEffect(() => saveJson(STORAGE_KEY, entries), [entries]);

  const record = useCallback((task: Task) => {
    const createdAt = task.created.getTime();
    const entry: HistoryEntry = {
      id: `${createdAt}-${task.title}`,
      title: task.title,
      description: task.description ?? '',
      due: task.due ?? '',
      notesHeightMm: task.notesHeightMm ?? DEFAULT_NOTES_HEIGHT_MM,
      createdAt,
      printedAt: Date.now(),
    };
    // A reprint moves the card back to the top.
    setEntries((current) => [entry, ...current.filter((item) => item.id !== entry.id)].slice(0, MAX_ENTRIES));
  }, []);

  const remove = useCallback((id: string) => setEntries((current) => current.filter((item) => item.id !== id)), []);

  const value = useMemo(() => ({ entries, record, remove }), [entries, record, remove]);
  return <HistoryContext.Provider value={value}>{children}</HistoryContext.Provider>;
}

export function useHistory(): HistoryContextValue {
  const value = useContext(HistoryContext);
  if (!value) {
    throw new Error('useHistory needs a HistoryProvider');
  }
  return value;
}
