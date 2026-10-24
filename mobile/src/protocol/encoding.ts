// Port of timiniprint/protocol/encoding.py: one packet per raster line, RLE or raw.
import { Command, feedPaperCmd, makePacket } from './commands';

/** One RLE run, `(color << 7) | length`, split every 127 pixels. */
export function encodeRun(color: number, count: number): number[] {
  const out: number[] = [];
  let left = count;
  while (left > 127) {
    out.push((color << 7) | 127);
    left -= 127;
  }
  if (left > 0) {
    out.push((color << 7) | left);
  }
  return out;
}

/** RLE-encodes a line of 0/1 pixels. */
export function rleEncodeLine(line: ArrayLike<number>): number[] {
  if (line.length === 0) {
    return [];
  }
  const runs: number[] = [];
  let color = line[0];
  let count = 1;
  for (let i = 1; i < line.length; i++) {
    if (line[i] === color) {
      count++;
    } else {
      runs.push(...encodeRun(color, count));
      color = line[i];
      count = 1;
    }
  }
  runs.push(...encodeRun(color, count));
  return runs;
}

/** 8 pixels per byte, the first one in bit 0 (lsbFirst) or bit 7; the last byte is padded with white. */
export function packLine(line: ArrayLike<number>, lsbFirst: boolean): Uint8Array {
  const out = new Uint8Array(Math.ceil(line.length / 8));
  for (let i = 0; i < line.length; i++) {
    if (line[i]) {
      out[i >> 3] |= lsbFirst ? 1 << (i & 7) : 0x80 >> (i & 7);
    }
  }
  return out;
}

/**
 * One packet per line: RLE (0xBF) when it is no longer than the raw line, raw (0xA2)
 * otherwise, plus a speed packet every `lineFeedEvery` lines.
 */
export function* iterLinePackets(
  pixels: Uint8Array,
  width: number,
  speed: number,
  compress: boolean,
  lsbFirst: boolean,
  newFormat: boolean,
  lineFeedEvery: number,
): Generator<Uint8Array> {
  if (width <= 0 || width % 8 !== 0) {
    throw new Error('Width must be a positive multiple of 8');
  }
  const height = Math.floor(pixels.length / width);
  const widthBytes = width / 8;
  for (let row = 0; row < height; row++) {
    const line = pixels.subarray(row * width, (row + 1) * width);
    const rle = compress ? rleEncodeLine(line) : null;
    yield rle && rle.length <= widthBytes
      ? makePacket(Command.compressedLine, rle, newFormat)
      : makePacket(Command.rawLine, packLine(line, lsbFirst), newFormat);
    if (lineFeedEvery && (row + 1) % lineFeedEvery === 0) {
      yield feedPaperCmd(speed, newFormat);
    }
  }
}
