// Port of timiniprint/protocol/responses.py: the packets sent back by the printer.
import { concatBytes } from './bytes';
import { Command, NEW_FORMAT_PREFIX } from './commands';

export const FLOW_CONTROL_PAUSE = 0x10;
export const FLOW_CONTROL_RESUME = 0x00;

const HEADER_LENGTH = 6;
const TRAILER_LENGTH = 2;
const MAX_PAYLOAD_LENGTH = 256;

/** A packet sent by the printer (flow control, device state reply, ...). */
export interface PrinterMessage {
  cmd: number;
  payload: Uint8Array;
  /** Date.now() when the message was parsed. */
  receivedAt: number;
}

/** True when the printer asks to pause sending, false to resume, null otherwise. */
export function flowPaused(message: PrinterMessage): boolean | null {
  if (message.cmd !== Command.flowControl || message.payload.length !== 1) {
    return null;
  }
  if (message.payload[0] === FLOW_CONTROL_PAUSE) {
    return true;
  }
  if (message.payload[0] === FLOW_CONTROL_RESUME) {
    return false;
  }
  return null;
}

function findHeader(buffer: Uint8Array): number {
  for (let i = 0; i + 1 < buffer.length; i++) {
    if (buffer[i] === 0x51 && buffer[i + 1] === 0x78) {
      return i;
    }
  }
  return -1;
}

/** Incrementally extracts `51 78` framed packets from the printer notifications. */
export class PrinterMessageParser {
  private buffer = new Uint8Array(0);

  feed(data: Uint8Array): PrinterMessage[] {
    let buffer = concatBytes([this.buffer, data]);
    const messages: PrinterMessage[] = [];
    for (;;) {
      const start = findHeader(buffer);
      if (start < 0) {
        // A trailing 0x51 may be the start of a header split across notifications.
        this.buffer = buffer.length > 0 && buffer[buffer.length - 1] === 0x51 ? buffer.slice(-1) : new Uint8Array(0);
        return messages;
      }
      buffer = buffer.subarray(start);
      if (buffer.length < HEADER_LENGTH) {
        break;
      }
      const length = buffer[4] | (buffer[5] << 8);
      if (length > MAX_PAYLOAD_LENGTH) {
        buffer = buffer.subarray(1);
        continue;
      }
      const total = HEADER_LENGTH + length + TRAILER_LENGTH;
      if (buffer.length < total) {
        break;
      }
      if (buffer[total - 1] !== 0xff) {
        buffer = buffer.subarray(1);
        continue;
      }
      messages.push({
        cmd: buffer[2],
        payload: buffer.slice(HEADER_LENGTH, HEADER_LENGTH + length),
        receivedAt: Date.now(),
      });
      buffer = buffer.subarray(total);
    }
    this.buffer = buffer.slice();
    return messages;
  }
}

/** Counts the packets with this command in a job built by this module. */
export function countCommands(data: Uint8Array, cmd: number): number {
  let count = 0;
  let offset = 0;
  while (offset + HEADER_LENGTH <= data.length) {
    if (data[offset] === NEW_FORMAT_PREFIX) {
      offset += 1;
      continue;
    }
    if (data[offset + 2] === cmd) {
      count++;
    }
    offset += HEADER_LENGTH + (data[offset + 4] | (data[offset + 5] << 8)) + TRAILER_LENGTH;
  }
  return count;
}
