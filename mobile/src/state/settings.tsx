import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { X6H, type PrintSettings } from '../protocol';
import { DEFAULT_LINE_SPACING, DEFAULT_NOTES_HEIGHT_MM, type LayoutOptions } from '../render';
import type { SavedPrinter } from '../printer/ble';
import { loadJson, saveJson } from './storage';

const STORAGE_KEY = 'settings';

export interface AppSettings {
  /** Heating energy: what makes printing fast or slow (8000 = profile default, 8 s a ticket). */
  energy: number;
  /** Density 1-5. */
  blackening: number;
  printSpeed: number;
  feedPadding: number;
  lineSpacing: number;
  /** Digits per line: sets the text size. */
  columns: number;
  notesHeightMm: number;
  /** Paper moved by the feed and retract buttons. */
  paperStepMm: number;
  printer: SavedPrinter | null;
}

/** Calibrated on the X6h: 3.4 s per ticket instead of 8 s, still crisp (see the CLI README). */
export const DEFAULT_APP_SETTINGS: AppSettings = {
  energy: 3000,
  blackening: 5,
  printSpeed: 1,
  feedPadding: 0,
  lineSpacing: DEFAULT_LINE_SPACING,
  columns: 35,
  notesHeightMm: DEFAULT_NOTES_HEIGHT_MM,
  paperStepMm: 24,
  printer: null,
};

export function printSettings(settings: AppSettings): PrintSettings {
  const { blackening, feedPadding, printSpeed, energy } = settings;
  return { blackening, feedPadding, printSpeed, energy };
}

export function layoutOptions(settings: AppSettings): LayoutOptions {
  return { width: X6H.width, dpi: X6H.dpi, columns: settings.columns, lineSpacing: settings.lineSpacing };
}

interface SettingsContextValue {
  settings: AppSettings;
  update(changes: Partial<AppSettings>): void;
}

const SettingsContext = createContext<SettingsContextValue | null>(null);

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<AppSettings>(() => ({
    ...DEFAULT_APP_SETTINGS,
    ...loadJson<Partial<AppSettings>>(STORAGE_KEY, {}),
  }));
  useEffect(() => saveJson(STORAGE_KEY, settings), [settings]);
  const update = useCallback((changes: Partial<AppSettings>) => setSettings((current) => ({ ...current, ...changes })), []);
  const value = useMemo(() => ({ settings, update }), [settings, update]);
  return <SettingsContext.Provider value={value}>{children}</SettingsContext.Provider>;
}

export function useSettings(): SettingsContextValue {
  const value = useContext(SettingsContext);
  if (!value) {
    throw new Error('useSettings needs a SettingsProvider');
  }
  return value;
}
