// Sends one job the way the Python transports do (timiniprint/transport): writes coalesced to
// the link size, held while the printer asks to pause (0xAE), then a wait for its answer to the
// state query that ends the job (0xA3), which comes once the paper has stopped.
import { Command, concatBytes, countCommands, flowPaused, iterTransferChunks, type PrinterMessage } from '../protocol';

/** How long the printer may keep the transfer paused. */
export const FLOW_CONTROL_TIMEOUT_MS = 30_000;
/** How long to wait for the printer to report the end of the job, once everything is sent. */
export const END_OF_JOB_TIMEOUT_MS = 10_000;

export interface PrinterLink {
  /** Largest write the link accepts, in bytes. */
  readonly maxWriteLength: number;
  write(chunk: Uint8Array): Promise<void>;
  /** Calls the listener with every message from the printer; returns the unsubscribe function. */
  subscribe(listener: (message: PrinterMessage) => void): () => void;
}

export interface SendOptions {
  chunkSize: number;
  /** Pause after each write. */
  intervalMs: number;
  flowTimeoutMs?: number;
  endTimeoutMs?: number;
  /** Called once every byte is written, when the wait for the end of printing starts. */
  onSent?: () => void;
}

export interface SendResult {
  bytes: number;
  writes: number;
  /** Time to write the job. */
  transferMs: number;
  /** Time until the printer reported the end of the job, null when it did not answer. */
  doneMs: number | null;
  /** That answer's payload: status byte first (0 = ok). */
  deviceState: Uint8Array | null;
}

export class FlowControlTimeoutError extends Error {
  constructor() {
    super("L'imprimante a suspendu l'envoi trop longtemps");
    this.name = 'FlowControlTimeoutError';
  }
}

/** Resolves waiters whenever a message arrives, or after their timeout. */
class MessageSignal {
  private readonly checks = new Set<() => void>();

  notify(): void {
    for (const check of Array.from(this.checks)) {
      check();
    }
  }

  waitFor(condition: () => boolean, timeoutMs: number): Promise<boolean> {
    if (condition()) {
      return Promise.resolve(true);
    }
    return new Promise((resolve) => {
      const finish = (met: boolean) => {
        clearTimeout(timer);
        this.checks.delete(check);
        resolve(met);
      };
      const check = () => {
        if (condition()) {
          finish(true);
        }
      };
      const timer = setTimeout(() => finish(false), timeoutMs);
      this.checks.add(check);
    });
  }
}

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

export async function sendJob(link: PrinterLink, packets: Uint8Array[], options: SendOptions): Promise<SendResult> {
  const job = concatBytes(packets);
  const expectedReplies = countCommands(job, Command.deviceState);
  const replies: PrinterMessage[] = [];
  const signal = new MessageSignal();
  let paused = false;
  const unsubscribe = link.subscribe((message) => {
    paused = flowPaused(message) ?? paused;
    if (message.cmd === Command.deviceState) {
      replies.push(message);
    }
    signal.notify();
  });
  try {
    const started = Date.now();
    const chunkSize = Math.max(1, Math.min(options.chunkSize, link.maxWriteLength));
    let writes = 0;
    for (const chunk of iterTransferChunks([job], chunkSize)) {
      if (paused && !(await signal.waitFor(() => !paused, options.flowTimeoutMs ?? FLOW_CONTROL_TIMEOUT_MS))) {
        throw new FlowControlTimeoutError();
      }
      await link.write(chunk);
      writes++;
      if (options.intervalMs > 0) {
        await sleep(options.intervalMs);
      }
    }
    const transferMs = Date.now() - started;
    options.onSent?.();
    await signal.waitFor(() => replies.length >= expectedReplies, options.endTimeoutMs ?? END_OF_JOB_TIMEOUT_MS);
    const last = expectedReplies > 0 ? replies[expectedReplies - 1] : undefined;
    return {
      bytes: job.length,
      writes,
      transferMs,
      doneMs: last ? last.receivedAt - started : null,
      deviceState: last?.payload ?? null,
    };
  } finally {
    unsubscribe();
  }
}
