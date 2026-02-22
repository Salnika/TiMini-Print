from __future__ import annotations

import unittest

from timiniprint.protocol.encoding import (
    build_line_packets,
    iter_line_packets,
    pack_line,
    rle_encode_line,
)


def packet_cmd(packet: bytes) -> int:
    return packet[2]


class ProtocolEncodingTests(unittest.TestCase):
    def test_pack_line_bit_order(self) -> None:
        line = [1, 0, 0, 0, 0, 0, 0, 0]
        self.assertEqual(pack_line(line, lsb_first=True), bytes([0x01]))
        self.assertEqual(pack_line(line, lsb_first=False), bytes([0x80]))

    def test_rle_encode_line_white_and_mixed(self) -> None:
        self.assertEqual(rle_encode_line([0, 0, 0, 0]), [4])
        self.assertEqual(rle_encode_line([1, 1, 0, 0]), [130, 2])

    def test_build_line_packets_uses_rle_when_shorter(self) -> None:
        packets = list(
            iter_line_packets(
                pixels=[0, 0, 0, 0, 0, 0, 0, 0],
                width=8,
                speed=20,
                compress=True,
                lsb_first=True,
                new_format=False,
                line_feed_every=0,
            )
        )
        self.assertEqual(len(packets), 1)
        self.assertEqual(packet_cmd(packets[0]), 0xBF)

    def test_build_line_packets_falls_back_to_raw_when_rle_is_larger(self) -> None:
        packets = list(
            iter_line_packets(
                pixels=[1, 0, 1, 0, 1, 0, 1, 0],
                width=8,
                speed=20,
                compress=True,
                lsb_first=True,
                new_format=False,
                line_feed_every=0,
            )
        )
        self.assertEqual(len(packets), 1)
        self.assertEqual(packet_cmd(packets[0]), 0xA2)

    def test_iter_line_packets_matches_build_line_packets(self) -> None:
        pixels = [
            1, 0, 1, 0, 1, 0, 1, 0,
            0, 1, 0, 1, 0, 1, 0, 1,
        ]
        built = build_line_packets(
            pixels=pixels,
            width=8,
            speed=20,
            compress=True,
            lsb_first=True,
            new_format=False,
            line_feed_every=1,
        )
        streamed = b"".join(
            iter_line_packets(
                pixels=pixels,
                width=8,
                speed=20,
                compress=True,
                lsb_first=True,
                new_format=False,
                line_feed_every=1,
            )
        )
        self.assertEqual(built, streamed)

    def test_invalid_width_raises(self) -> None:
        with self.assertRaises(ValueError):
            list(
                iter_line_packets(
                    pixels=[1, 0, 1],
                    width=3,
                    speed=20,
                    compress=True,
                    lsb_first=True,
                    new_format=False,
                    line_feed_every=0,
                )
            )


if __name__ == "__main__":
    unittest.main()
