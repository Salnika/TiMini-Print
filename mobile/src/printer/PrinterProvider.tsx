// The printer as the screens see it: one job at a time, the link kept open between jobs and
// closed after a minute of rest or when the app leaves the screen, so that the Mac can use the
// printer again (it accepts a single connection).
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { AppState } from 'react-native';

import { X6H, iterJob, jobParameters, paperCmd, retractPaperCmd, toHex, type Raster } from '../protocol';
import { printSettings, useSettings } from '../state/settings';
import { BlePrinterLink, describeBleError, findPrinter, requireBluetooth, type SavedPrinter } from './ble';
import { sendJob } from './send';

const IDLE_DISCONNECT_MS = 60_000;
const SEARCH_TIMEOUT_MS = 8_000;
/** Paper moved by one feed or retract command: 48 dots at 200 dpi. */
const PAPER_COMMAND_MM = (48 / X6H.dpi) * 25.4;

export type PrinterPhase = 'idle' | 'searching' | 'connecting' | 'sending' | 'printing';

export interface PrintOutcome {
  /** Time until the printer reported the end of the job, null when it did not answer. */
  doneMs: number | null;
  transferMs: number;
  bytes: number;
  writes: number;
  /** The printer's end-of-job state in hex, status byte first. */
  deviceState: string | null;
  /** The status byte is not 0: paper, cover or overheating, the printer does not say which. */
  problem: boolean;
}

interface PrinterContextValue {
  phase: PrinterPhase;
  connected: boolean;
  lastPrint: PrintOutcome | null;
  error: string | null;
  print(raster: Raster): Promise<PrintOutcome>;
  feed(): Promise<void>;
  retract(): Promise<void>;
  /** Forgets the open link, e.g. after choosing another printer. */
  disconnect(): Promise<void>;
}

const PrinterContext = createContext<PrinterContextValue | null>(null);

export function PrinterProvider({ children }: { children: ReactNode }) {
  const { settings, update } = useSettings();
  const [phase, setPhase] = useState<PrinterPhase>('idle');
  const [connected, setConnected] = useState(false);
  const [lastPrint, setLastPrint] = useState<PrintOutcome | null>(null);
  const [error, setError] = useState<string | null>(null);
  const link = useRef<BlePrinterLink | null>(null);
  const busy = useRef(false);
  const idleTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const disconnect = useCallback(async () => {
    if (idleTimer.current) {
      clearTimeout(idleTimer.current);
      idleTimer.current = null;
    }
    const current = link.current;
    link.current = null;
    setConnected(false);
    await current?.disconnect();
  }, []);

  const connect = useCallback(async (printer: SavedPrinter) => {
    setPhase('connecting');
    const opened = await BlePrinterLink.connect(printer.id, (closed) => {
      if (link.current === closed) {
        link.current = null;
        setConnected(false);
      }
    });
    link.current = opened;
    setConnected(true);
    return opened;
  }, []);

  const saved = settings.printer;
  const ensureLink = useCallback(async (): Promise<BlePrinterLink> => {
    if (link.current?.isConnected) {
      return link.current;
    }
    await requireBluetooth();
    if (saved) {
      try {
        return await connect(saved);
      } catch {
        // Unknown to this phone (reinstall) or renamed: look for it again.
      }
    }
    setPhase('searching');
    const found = await findPrinter(SEARCH_TIMEOUT_MS);
    update({ printer: found });
    return connect(found);
  }, [connect, saved, update]);

  /** Runs one printer operation at a time, and closes the link after a rest. */
  const run = useCallback(
    async <T,>(operation: (opened: BlePrinterLink) => Promise<T>): Promise<T> => {
      if (busy.current) {
        throw new Error("L'imprimante est déjà occupée.");
      }
      busy.current = true;
      if (idleTimer.current) {
        clearTimeout(idleTimer.current);
      }
      setError(null);
      try {
        return await operation(await ensureLink());
      } catch (caught) {
        const message = describeBleError(caught);
        setError(message);
        throw new Error(message);
      } finally {
        busy.current = false;
        setPhase('idle');
        idleTimer.current = setTimeout(() => void disconnect(), IDLE_DISCONNECT_MS);
      }
    },
    [disconnect, ensureLink],
  );

  const print = useCallback(
    (raster: Raster) =>
      run(async (opened) => {
        const params = jobParameters(X6H, printSettings(settings), true);
        setPhase('sending');
        const result = await sendJob(opened, Array.from(iterJob(raster, params)), {
          chunkSize: X6H.chunkSize,
          intervalMs: X6H.chunkIntervalMs,
          onSent: () => setPhase('printing'),
        });
        const outcome: PrintOutcome = {
          doneMs: result.doneMs,
          transferMs: result.transferMs,
          bytes: result.bytes,
          writes: result.writes,
          deviceState: result.deviceState ? toHex(result.deviceState) : null,
          problem: (result.deviceState?.[0] ?? 0) !== 0,
        };
        setLastPrint(outcome);
        return outcome;
      }),
    [run, settings],
  );

  /** The command repeated to move the paper by the step chosen in the settings. */
  const paperStep = Math.max(1, Math.round(settings.paperStepMm / PAPER_COMMAND_MM));
  const movePaper = useCallback(
    (packet: Uint8Array) =>
      run(async (opened) => {
        setPhase('sending');
        await sendJob(opened, Array.from({ length: paperStep }, () => packet), { chunkSize: X6H.chunkSize, intervalMs: 0 });
      }),
    [run, paperStep],
  );

  const feed = useCallback(() => movePaper(paperCmd(X6H.dpi, X6H.newFormat)), [movePaper]);
  const retract = useCallback(() => movePaper(retractPaperCmd(X6H.dpi, X6H.newFormat)), [movePaper]);

  useEffect(() => {
    const subscription = AppState.addEventListener('change', (state) => {
      if (state === 'background') {
        void disconnect();
      }
    });
    return () => {
      subscription.remove();
      void disconnect();
    };
  }, [disconnect]);

  const value = useMemo(
    () => ({ phase, connected, lastPrint, error, print, feed, retract, disconnect }),
    [phase, connected, lastPrint, error, print, feed, retract, disconnect],
  );
  return <PrinterContext.Provider value={value}>{children}</PrinterContext.Provider>;
}

export function usePrinter(): PrinterContextValue {
  const value = useContext(PrinterContext);
  if (!value) {
    throw new Error('usePrinter needs a PrinterProvider');
  }
  return value;
}

export const PHASE_LABELS: Record<PrinterPhase, string> = {
  idle: '',
  searching: "Recherche de l'imprimante…",
  connecting: 'Connexion…',
  sending: 'Envoi…',
  printing: 'Impression…',
};

/** "Imprimé en 3,4 s", or what the printer did not confirm. */
export function describeOutcome(outcome: PrintOutcome): string {
  if (outcome.problem) {
    return `L'imprimante signale un problème (état ${outcome.deviceState}) : papier, capot ?`;
  }
  if (outcome.doneMs === null) {
    return "Envoyé, mais l'imprimante n'a pas confirmé la fin de l'impression.";
  }
  return `Imprimé en ${(outcome.doneMs / 1000).toFixed(1).replace('.', ',')} s`;
}
