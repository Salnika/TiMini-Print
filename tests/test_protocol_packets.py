from __future__ import annotations

import unittest

from timiniprint.protocol.commands import (
    advance_paper_cmd,
    blackening_cmd,
    crc8_value,
    energy_cmd,
    feed_paper_cmd,
    make_packet,
    paper_cmd,
    retract_paper_cmd,
)


def unpack_packet(packet: bytes, *, new_format: bool) -> tuple[int, bytes, int, int]:
    body = packet[1:] if new_format else packet
    if new_format:
        if packet[0] != 0x12:
            raise AssertionError("Missing new-format prefix byte")
    if body[0:2] != bytes([0x51, 0x78]):
        raise AssertionError("Invalid packet header")
    cmd = body[2]
    length = body[4] | (body[5] << 8)
    payload = body[6 : 6 + length]
    checksum = body[6 + length]
    trailer = body[7 + length]
    return cmd, payload, checksum, trailer


class ProtocolPacketTests(unittest.TestCase):
    def test_make_packet_old_and_new_format(self) -> None:
        payload = bytes([0x01, 0x02, 0x03])
        old_packet = make_packet(0xA1, payload, new_format=False)
        new_packet = make_packet(0xA1, payload, new_format=True)

        cmd_old, payload_old, crc_old, trailer_old = unpack_packet(old_packet, new_format=False)
        cmd_new, payload_new, crc_new, trailer_new = unpack_packet(new_packet, new_format=True)

        self.assertEqual(cmd_old, 0xA1)
        self.assertEqual(payload_old, payload)
        self.assertEqual(crc_old, crc8_value(payload))
        self.assertEqual(trailer_old, 0xFF)

        self.assertEqual(cmd_new, 0xA1)
        self.assertEqual(payload_new, payload)
        self.assertEqual(crc_new, crc8_value(payload))
        self.assertEqual(trailer_new, 0xFF)

    def test_blackening_is_clamped(self) -> None:
        low_cmd = blackening_cmd(-10, new_format=False)
        high_cmd = blackening_cmd(99, new_format=False)
        _, low_payload, _, _ = unpack_packet(low_cmd, new_format=False)
        _, high_payload, _, _ = unpack_packet(high_cmd, new_format=False)
        self.assertEqual(low_payload, b"1")
        self.assertEqual(high_payload, b"5")

    def test_energy_cmd_is_empty_when_non_positive(self) -> None:
        self.assertEqual(energy_cmd(0, new_format=False), b"")
        self.assertEqual(energy_cmd(-1, new_format=True), b"")

    def test_paper_commands_payload(self) -> None:
        paper_200 = paper_cmd(200, new_format=False)
        paper_300 = paper_cmd(300, new_format=False)
        advance_200 = advance_paper_cmd(200, new_format=False)
        retract_200 = retract_paper_cmd(200, new_format=False)

        paper_cmd_200, payload_200, _, _ = unpack_packet(paper_200, new_format=False)
        paper_cmd_300, payload_300, _, _ = unpack_packet(paper_300, new_format=False)
        advance_cmd, advance_payload, _, _ = unpack_packet(advance_200, new_format=False)
        retract_cmd, retract_payload, _, _ = unpack_packet(retract_200, new_format=False)

        self.assertEqual(paper_cmd_200, 0xA1)
        self.assertEqual(payload_200, bytes([0x30, 0x00]))
        self.assertEqual(paper_cmd_300, 0xA1)
        self.assertEqual(payload_300, bytes([0x48, 0x00]))
        self.assertEqual(advance_cmd, 0xA1)
        self.assertEqual(advance_payload, bytes([0x30, 0x00]))
        self.assertEqual(retract_cmd, 0xA0)
        self.assertEqual(retract_payload, bytes([0x30, 0x00]))

    def test_feed_paper_command_payload(self) -> None:
        packet = feed_paper_cmd(20, new_format=False)
        cmd, payload, _, _ = unpack_packet(packet, new_format=False)
        self.assertEqual(cmd, 0xBD)
        self.assertEqual(payload, bytes([20]))


if __name__ == "__main__":
    unittest.main()
