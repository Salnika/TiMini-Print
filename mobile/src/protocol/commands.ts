// Port of timiniprint/protocol/commands.py: packet framing and the command packets.

export const Command = {
  retractPaper: 0xa0,
  /** Paper advance: sent twice at the end of a job, also the manual feed. */
  advancePaper: 0xa1,
  rawLine: 0xa2,
  /** Device state query: the printer answers once it reached it in the job. */
  deviceState: 0xa3,
  blackening: 0xa4,
  /** Sent by the printer: 0x10 pauses the transfer, 0x00 resumes it. */
  flowControl: 0xae,
  energy: 0xaf,
  /** Print speed before the lines, feed padding after them. */
  speed: 0xbd,
  printMode: 0xbe,
  compressedLine: 0xbf,
} as const;

export const NEW_FORMAT_PREFIX = 0x12;

const EMPTY = new Uint8Array(0);

const CRC8_TABLE = Uint8Array.from({ length: 256 }, (_, value) => {
  let crc = value;
  for (let bit = 0; bit < 8; bit++) {
    crc = crc & 0x80 ? ((crc << 1) ^ 0x07) & 0xff : (crc << 1) & 0xff;
  }
  return crc;
});

/** CRC-8 with polynomial 0x07 and initial value 0, the checksum of every packet payload. */
export function crc8(data: ArrayLike<number>): number {
  let crc = 0;
  for (let i = 0; i < data.length; i++) {
    crc = CRC8_TABLE[crc ^ data[i]];
  }
  return crc;
}

/** `51 78 cmd 00 length(LE16) payload crc8(payload) FF`, prefixed by 0x12 in the new format. */
export function makePacket(cmd: number, payload: ArrayLike<number>, newFormat: boolean): Uint8Array {
  const start = newFormat ? 1 : 0;
  const packet = new Uint8Array(start + payload.length + 8);
  if (newFormat) {
    packet[0] = NEW_FORMAT_PREFIX;
  }
  packet.set([0x51, 0x78, cmd & 0xff, 0x00, payload.length & 0xff, (payload.length >> 8) & 0xff], start);
  packet.set(payload, start + 6);
  packet[start + 6 + payload.length] = crc8(payload);
  packet[start + 7 + payload.length] = 0xff;
  return packet;
}

/** Density 1-5, clamped. */
export function blackeningCmd(level: number, newFormat: boolean): Uint8Array {
  return makePacket(Command.blackening, [0x30 + Math.max(1, Math.min(5, level))], newFormat);
}

/** Heating energy, little-endian. Empty when energy <= 0: the printer keeps its own. */
export function energyCmd(energy: number, newFormat: boolean): Uint8Array {
  if (energy <= 0) {
    return EMPTY;
  }
  if (energy > 0xffff) {
    throw new RangeError(`Energy must be at most 65535, got ${energy}`);
  }
  return makePacket(Command.energy, [energy & 0xff, energy >> 8], newFormat);
}

export function printModeCmd(isText: boolean, newFormat: boolean): Uint8Array {
  return makePacket(Command.printMode, [isText ? 1 : 0], newFormat);
}

export function feedPaperCmd(speed: number, newFormat: boolean): Uint8Array {
  return makePacket(Command.speed, [speed & 0xff], newFormat);
}

function paperPayload(dpi: number): number[] {
  return dpi === 300 ? [0x48, 0x00] : [0x30, 0x00];
}

export function paperCmd(dpi: number, newFormat: boolean): Uint8Array {
  return makePacket(Command.advancePaper, paperPayload(dpi), newFormat);
}

export function retractPaperCmd(dpi: number, newFormat: boolean): Uint8Array {
  return makePacket(Command.retractPaper, paperPayload(dpi), newFormat);
}

export function devStateCmd(newFormat: boolean): Uint8Array {
  return makePacket(Command.deviceState, [0x00], newFormat);
}
