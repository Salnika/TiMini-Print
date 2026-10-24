import { CALIBRATED_SETTINGS, X6H, concatBytes, iterJob, jobParameters, paperCmd, toHex, type PrinterMessage } from '../../protocol';
import { FlowControlTimeoutError, sendJob, type PrinterLink } from '../send';

const PAUSE = { cmd: 0xae, payload: [0x10] };
const RESUME = { cmd: 0xae, payload: [0x00] };
const DONE = { cmd: 0xa3, payload: [0x00, 0x0e, 0x28] };

/** Records writes and lets each test script the printer's answers. */
class FakePrinter implements PrinterLink {
  readonly writes: Uint8Array[] = [];
  readonly listeners = new Set<(message: PrinterMessage) => void>();

  constructor(
    readonly maxWriteLength: number,
    private readonly onWrite: (printer: FakePrinter) => void = () => {},
  ) {}

  async write(chunk: Uint8Array): Promise<void> {
    this.writes.push(chunk);
    this.onWrite(this);
  }

  subscribe(listener: (message: PrinterMessage) => void): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  answer({ cmd, payload }: { cmd: number; payload: number[] }): void {
    for (const listener of this.listeners) {
      listener({ cmd, payload: Uint8Array.from(payload), receivedAt: Date.now() });
    }
  }

  get written(): number {
    return this.writes.reduce((total, write) => total + write.length, 0);
  }
}

function taskJob(): Uint8Array[] {
  const width = X6H.width;
  const pixels = Uint8Array.from({ length: width * 120 }, (_, i) => ((i % width) * 7 + Math.floor(i / width)) % 5 === 0 ? 1 : 0);
  return Array.from(iterJob({ width, pixels }, jobParameters(X6H, CALIBRATED_SETTINGS, true)));
}

const FAST = { chunkSize: X6H.chunkSize, intervalMs: 0 };

describe('sendJob', () => {
  test('writes the whole job in chunks the link accepts, then waits for the end of printing', async () => {
    const packets = taskJob();
    const job = concatBytes(packets);
    const printer = new FakePrinter(100, (fake) => {
      if (fake.written === job.length) {
        setTimeout(() => fake.answer(DONE), 5);
      }
    });

    const result = await sendJob(printer, packets, FAST);

    expect(toHex(concatBytes(printer.writes))).toBe(toHex(job));
    expect(printer.writes.every((write) => write.length <= 100)).toBe(true);
    expect(result.writes).toBe(Math.ceil(job.length / 100));
    expect(result.doneMs).not.toBeNull();
    expect(toHex(result.deviceState ?? new Uint8Array())).toBe('000e28');
    expect(printer.listeners.size).toBe(0);
  });

  test('uses the profile chunk size when the link accepts more', async () => {
    const printer = new FakePrinter(512, (fake) => fake.answer(DONE));
    await sendJob(printer, taskJob(), FAST);
    expect(Math.max(...printer.writes.map((write) => write.length))).toBe(X6H.chunkSize);
  });

  test('holds the writes while the printer pauses the transfer', async () => {
    let resumed = false;
    const sizesWhilePaused: number[] = [];
    const printer = new FakePrinter(180, (fake) => {
      if (fake.writes.length === 1) {
        fake.answer(PAUSE);
        setTimeout(() => {
          resumed = true;
          fake.answer(RESUME);
        }, 20);
      } else if (!resumed) {
        sizesWhilePaused.push(fake.writes.length);
      }
      if (fake.writes.length === 3) {
        fake.answer(DONE);
      }
    });

    await sendJob(printer, taskJob(), FAST);

    expect(sizesWhilePaused).toEqual([]);
    expect(resumed).toBe(true);
  });

  test('fails when the printer stays paused', async () => {
    const printer = new FakePrinter(180, (fake) => fake.answer(PAUSE));
    await expect(sendJob(printer, taskJob(), { ...FAST, flowTimeoutMs: 20 })).rejects.toBeInstanceOf(FlowControlTimeoutError);
    expect(printer.writes).toHaveLength(1);
  });

  test('reports no end time when the printer does not answer', async () => {
    const printer = new FakePrinter(180);
    const result = await sendJob(printer, taskJob(), { ...FAST, endTimeoutMs: 20 });
    expect(result.doneMs).toBeNull();
    expect(result.deviceState).toBeNull();
  });

  test('a paper feed has no state query to wait for', async () => {
    const printer = new FakePrinter(180);
    const result = await sendJob(printer, [paperCmd(X6H.dpi, X6H.newFormat)], { ...FAST, endTimeoutMs: 60_000 });
    expect(result).toMatchObject({ bytes: 10, writes: 1, doneMs: null });
  });
});
