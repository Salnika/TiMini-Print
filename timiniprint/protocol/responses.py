from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import List, Optional

FLOW_CONTROL_CMD = 0xAE
FLOW_CONTROL_PAUSE = 0x10
FLOW_CONTROL_RESUME = 0x00
# Device state: queried at the end of every job; the printer answers once it got there.
DEV_STATE_CMD = 0xA3
NEW_FORMAT_PREFIX = 0x12

_HEADER = b"\x51\x78"
_HEADER_LEN = 6
_TRAILER_LEN = 2
_MAX_PAYLOAD_LEN = 256


@dataclass(frozen=True)
class PrinterMessage:
    """A packet sent by the printer (flow control, device state reply, ...)."""

    cmd: int
    payload: bytes
    # time.monotonic() when the message was parsed.
    received_at: float = field(default=0.0, compare=False)

    @property
    def flow_paused(self) -> Optional[bool]:
        """True when the printer asks to pause sending, False to resume, None otherwise."""
        if self.cmd != FLOW_CONTROL_CMD or len(self.payload) != 1:
            return None
        if self.payload[0] == FLOW_CONTROL_PAUSE:
            return True
        if self.payload[0] == FLOW_CONTROL_RESUME:
            return False
        return None


class PrinterMessageParser:
    """Incrementally extract 0x51 0x78 framed packets from the printer output stream."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> List[PrinterMessage]:
        self._buffer += data
        messages: List[PrinterMessage] = []
        while True:
            start = self._buffer.find(_HEADER)
            if start < 0:
                keep = 1 if self._buffer.endswith(_HEADER[:1]) else 0
                del self._buffer[: len(self._buffer) - keep]
                return messages
            del self._buffer[:start]
            if len(self._buffer) < _HEADER_LEN:
                return messages
            length = self._buffer[4] | (self._buffer[5] << 8)
            if length > _MAX_PAYLOAD_LEN:
                del self._buffer[:1]
                continue
            total = _HEADER_LEN + length + _TRAILER_LEN
            if len(self._buffer) < total:
                return messages
            if self._buffer[total - 1] != 0xFF:
                del self._buffer[:1]
                continue
            payload = bytes(self._buffer[_HEADER_LEN : _HEADER_LEN + length])
            messages.append(PrinterMessage(cmd=self._buffer[2], payload=payload, received_at=time.monotonic()))
            del self._buffer[:total]


def count_commands(data: bytes, cmd: int) -> int:
    """Count the packets with this command in a job built by this package."""
    count = 0
    offset = 0
    while offset + _HEADER_LEN <= len(data):
        if data[offset] == NEW_FORMAT_PREFIX:
            offset += 1
            continue
        if data[offset + 2] == cmd:
            count += 1
        offset += _HEADER_LEN + (data[offset + 4] | (data[offset + 5] << 8)) + _TRAILER_LEN
    return count
