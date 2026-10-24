import type { SkImage } from '@shopify/react-native-skia';
import { useCallback, useEffect, useRef, useState } from 'react';

import { describeOutcome, usePrinter, type PrintOutcome } from '../printer/PrinterProvider';
import type { Raster } from '../protocol';
import { renderReceipt, type LayoutOptions, type RenderedReceipt } from '../render';
import type { StatusMessage } from './ui';

const PREVIEW_DELAY_MS = 120;
/** Long enough for the next picture to be on screen. */
const DISPOSE_DELAY_MS = 1000;

/** The receipt drawn a moment after the text stops changing. */
export function useRenderedReceipt(markup: string, options: LayoutOptions): { rendered: RenderedReceipt | null; error: string | null } {
  const [state, setState] = useState<{ rendered: RenderedReceipt | null; error: string | null }>({ rendered: null, error: null });
  const shown = useRef<SkImage | null>(null);
  const { width, columns, lineSpacing, dpi } = options;
  useEffect(() => {
    const timer = setTimeout(() => {
      const previous = shown.current;
      try {
        const rendered = renderReceipt(markup, { width, columns, lineSpacing, dpi });
        shown.current = rendered.image;
        setState({ rendered, error: null });
      } catch (caught) {
        shown.current = null;
        setState({ rendered: null, error: caught instanceof Error ? caught.message : String(caught) });
      }
      // Skia pictures hold native memory that the JS garbage collector does not see.
      if (previous) {
        setTimeout(() => previous.dispose(), DISPOSE_DELAY_MS);
      }
    }, PREVIEW_DELAY_MS);
    return () => clearTimeout(timer);
  }, [markup, width, columns, lineSpacing, dpi]);
  return state;
}

/** Prints a raster and keeps a sentence about how it went. */
export function usePrintAction() {
  const { print } = usePrinter();
  const [message, setMessage] = useState<StatusMessage | null>(null);
  const run = useCallback(
    async (raster: Raster): Promise<PrintOutcome | null> => {
      setMessage(null);
      try {
        const outcome = await print(raster);
        setMessage({ text: describeOutcome(outcome), tone: outcome.problem || outcome.doneMs === null ? 'warning' : 'success' });
        return outcome;
      } catch (caught) {
        setMessage({ text: caught instanceof Error ? caught.message : String(caught), tone: 'error' });
        return null;
      }
    },
    [print],
  );
  return { run, message };
}

/** The current time, refreshed every 15 s: the creation date printed on task cards. */
export function useMinuteClock(): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 15_000);
    return () => clearInterval(timer);
  }, []);
  return now;
}
