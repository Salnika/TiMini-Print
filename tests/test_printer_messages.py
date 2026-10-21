from __future__ import annotations

import unittest

import time

from timiniprint.protocol import build_job
from timiniprint.protocol.responses import DEV_STATE_CMD, PrinterMessage, PrinterMessageParser, count_commands

PAUSE = bytes.fromhex("51 78 ae 01 01 00 10 70 ff")
RESUME = bytes.fromhex("51 78 ae 01 01 00 00 00 ff")
STATE_REPLY = bytes.fromhex("51 78 a3 01 03 00 00 0f 24 00 ff")


class PrinterMessageParserTests(unittest.TestCase):
    def test_parses_flow_control_messages(self) -> None:
        messages = PrinterMessageParser().feed(PAUSE + RESUME)

        self.assertEqual(
            messages,
            [
                PrinterMessage(cmd=0xAE, payload=b"\x10"),
                PrinterMessage(cmd=0xAE, payload=b"\x00"),
            ],
        )
        self.assertIs(messages[0].flow_paused, True)
        self.assertIs(messages[1].flow_paused, False)

    def test_other_messages_are_not_flow_control(self) -> None:
        (message,) = PrinterMessageParser().feed(STATE_REPLY)

        self.assertEqual(message.cmd, 0xA3)
        self.assertEqual(message.payload, bytes([0x00, 0x0F, 0x24]))
        self.assertIsNone(message.flow_paused)
        self.assertIsNone(PrinterMessage(cmd=0xAE, payload=b"\x42").flow_paused)

    def test_reassembles_packets_split_across_reads(self) -> None:
        parser = PrinterMessageParser()

        self.assertEqual(parser.feed(PAUSE[:1]), [])
        self.assertEqual(parser.feed(PAUSE[1:5]), [])
        self.assertEqual(parser.feed(PAUSE[5:] + RESUME[:3]), [PrinterMessage(0xAE, b"\x10")])
        self.assertEqual(parser.feed(RESUME[3:]), [PrinterMessage(0xAE, b"\x00")])

    def test_skips_noise_and_bad_frames(self) -> None:
        bad_trailer = PAUSE[:-1] + b"\x00"
        huge_length = bytes.fromhex("51 78 ae 01 ff ff")
        stream = b"\x00\x12" + bad_trailer + huge_length + b"\x51\x99" + RESUME

        self.assertEqual(PrinterMessageParser().feed(stream), [PrinterMessage(0xAE, b"\x00")])

    def test_messages_are_timestamped(self) -> None:
        before = time.monotonic()
        (message,) = PrinterMessageParser().feed(STATE_REPLY)
        self.assertGreaterEqual(message.received_at, before)


class CountCommandsTests(unittest.TestCase):
    def test_counts_end_of_job_state_queries(self) -> None:
        for new_format in (False, True):
            job = build_job(
                pixels=[1, 0] * 8 * 3,
                width=16,
                is_text=True,
                speed=10,
                energy=8000,
                blackening=3,
                compress=True,
                lsb_first=True,
                new_format=new_format,
                feed_padding=0,
                dev_dpi=200,
            )
            with self.subTest(new_format=new_format):
                self.assertEqual(count_commands(job, DEV_STATE_CMD), 1)
                self.assertEqual(count_commands(job + job, DEV_STATE_CMD), 2)
                self.assertEqual(count_commands(job, 0xA2), 3)


if __name__ == "__main__":
    unittest.main()
