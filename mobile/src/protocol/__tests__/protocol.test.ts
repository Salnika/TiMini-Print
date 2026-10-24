// Byte-for-byte parity with the Python encoder. The fixtures come from
// tools/export_fixtures.py; regenerate them with `python3 tools/export_fixtures.py`.
import fixtures from './fixtures/protocol.json';
import {
  CALIBRATED_SETTINGS,
  Command,
  DEFAULT_SETTINGS,
  type JobParameters,
  type PrinterMessage,
  PrinterMessageParser,
  type Raster,
  X6H,
  blackeningCmd,
  buildJob,
  countCommands,
  crc8,
  devStateCmd,
  energyCmd,
  feedPaperCmd,
  flowPaused,
  fromBase64,
  fromHex,
  iterJob,
  iterTransferChunks,
  jobParameters,
  makePacket,
  packLine,
  paperCmd,
  printModeCmd,
  retractPaperCmd,
  rleEncodeLine,
  toBase64,
  toHex,
} from '..';

type CommandCase = (typeof fixtures.commands)[number];
type JobCase = (typeof fixtures.jobs)[number];
type CommandBuilder = (value: number, newFormat: boolean) => Uint8Array;

const COMMAND_BUILDERS: Partial<Record<string, CommandBuilder>> = {
  blackening: blackeningCmd,
  energy: energyCmd,
  print_mode: (value, newFormat) => printModeCmd(value === 1, newFormat),
  speed: feedPaperCmd,
  paper: paperCmd,
  retract: retractPaperCmd,
  device_state: (_, newFormat) => devStateCmd(newFormat),
};

function buildCommand(item: CommandCase): Uint8Array {
  if (item.name === 'packet') {
    return makePacket(item.cmd ?? -1, fromHex(item.payload ?? ''), item.new_format);
  }
  const build = COMMAND_BUILDERS[item.name];
  if (!build) {
    throw new Error(`Unknown command fixture: ${item.name}`);
  }
  return build(item.value ?? 0, item.new_format);
}

function jobCase(name: string): JobCase {
  const item = fixtures.jobs.find((job) => job.name === name);
  if (!item) {
    throw new Error(`Unknown job fixture: ${name}`);
  }
  return item;
}

/** Rows are packed MSB first and every width is a multiple of 8, so the bits are contiguous. */
function rasterOf(item: JobCase): Raster {
  const packed = fromBase64(item.raster);
  const pixels = Uint8Array.from({ length: item.width * item.height }, (_, i) => (packed[i >> 3] >> (7 - (i & 7))) & 1);
  return { width: item.width, pixels };
}

function paramsOf(item: JobCase): JobParameters {
  return {
    isText: item.is_text,
    speed: item.speed,
    energy: item.energy,
    blackening: item.blackening,
    compress: item.compress,
    lsbFirst: item.lsb_first,
    newFormat: item.new_format,
    feedPadding: item.feed_padding,
    dpi: item.dev_dpi,
  };
}

/** Reports the length and the first differing offset instead of two 20 KB strings. */
function expectSameBytes(actual: Uint8Array, expected: Uint8Array): void {
  let firstDifference = actual.findIndex((byte, i) => byte !== expected[i]);
  if (firstDifference < 0 && actual.length !== expected.length) {
    firstDifference = Math.min(actual.length, expected.length);
  }
  expect({ length: actual.length, firstDifference }).toEqual({ length: expected.length, firstDifference: -1 });
}

describe('crc8', () => {
  test.each(fixtures.crc8)('case $#', ({ data, crc }) => {
    expect(crc8(fromHex(data))).toBe(crc);
  });
});

describe('command packets', () => {
  test.each(fixtures.commands)('$name $value, new format $new_format', (item) => {
    expect(toHex(buildCommand(item))).toBe(item.packet);
  });

  test('energy above 16 bits is rejected', () => {
    expect(() => energyCmd(0x10000, false)).toThrow(RangeError);
  });
});

describe('line encoding', () => {
  test.each(fixtures.lines)('$name', (line) => {
    const pixels = Uint8Array.from(line.bits, Number);
    expect(toHex(Uint8Array.from(rleEncodeLine(pixels)))).toBe(line.rle);
    expect(toHex(packLine(pixels, true))).toBe(line.packed_lsb);
    expect(toHex(packLine(pixels, false))).toBe(line.packed_msb);
  });
});

describe('print jobs', () => {
  test.each(fixtures.jobs)('$name', (item) => {
    const raster = rasterOf(item);
    const params = paramsOf(item);
    const job = buildJob(raster, params);

    expectSameBytes(job, fromBase64(item.job));
    expect(toBase64(job)).toBe(item.job);
    expect(Array.from(iterJob(raster, params))).toHaveLength(item.packet_count);
    expect(countCommands(job, Command.deviceState)).toBe(item.state_queries);
  });

  test('a width that is not a multiple of 8 is rejected', () => {
    const raster = { width: 12, pixels: new Uint8Array(24) };
    expect(() => buildJob(raster, paramsOf(jobCase('rows_384')))).toThrow('multiple of 8');
  });
});

describe('transfer chunks', () => {
  test.each(fixtures.chunks)('$name', (item) => {
    const chunks = Array.from(iterTransferChunks(item.packets.map(fromBase64), item.size));
    expect(chunks.map(toBase64)).toEqual(item.chunks);
  });

  test('a chunk size below 1 is rejected', () => {
    expect(() => iterTransferChunks([], 0).next()).toThrow(RangeError);
  });
});

describe('printer messages', () => {
  test.each(fixtures.messages)('$name', (item) => {
    const stream = fromHex(item.stream);
    const parser = new PrinterMessageParser();
    const messages: PrinterMessage[] = [];
    let offset = 0;
    for (const size of item.feeds) {
      messages.push(...parser.feed(stream.subarray(offset, offset + size)));
      offset += size;
    }
    messages.push(...parser.feed(stream.subarray(offset)));

    const parsed = messages.map((message) => ({
      cmd: message.cmd,
      payload: toHex(message.payload),
      flow_paused: flowPaused(message),
    }));
    expect(parsed).toEqual(item.messages);
  });
});

describe('X6h profile', () => {
  test('matches the Python model registry', () => {
    const profile = fixtures.profile;
    expect(X6H).toEqual({
      model: profile.model,
      width: profile.width,
      dpi: profile.dpi,
      textSpeed: profile.text_speed,
      imageSpeed: profile.image_speed,
      textEnergy: profile.text_energy,
      imageEnergy: profile.image_energy,
      compress: profile.compress,
      lsbFirst: profile.lsb_first,
      newFormat: profile.new_format,
      chunkSize: profile.chunk_size,
      chunkIntervalMs: profile.chunk_interval_ms,
    });
  });

  test('default settings give the CLI text job', () => {
    expect(jobParameters(X6H, DEFAULT_SETTINGS, true)).toEqual(paramsOf(jobCase('rows_384')));
  });

  test('calibrated settings give the calibrated job', () => {
    expect(jobParameters(X6H, CALIBRATED_SETTINGS, true)).toEqual(paramsOf(jobCase('task_card_384')));
  });
});

describe('base64', () => {
  test.each([
    ['', ''],
    ['f', 'Zg=='],
    ['fo', 'Zm8='],
    ['foo', 'Zm9v'],
    ['foob', 'Zm9vYg=='],
    ['fooba', 'Zm9vYmE='],
    ['foobar', 'Zm9vYmFy'],
  ])('%j', (text, encoded) => {
    const bytes = Uint8Array.from(text, (char) => char.charCodeAt(0));
    expect(toBase64(bytes)).toBe(encoded);
    expect(toHex(fromBase64(encoded))).toBe(toHex(bytes));
  });
});
