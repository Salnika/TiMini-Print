from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from timiniprint.app import cli as timini_cli
from timiniprint.devices.models import PrinterModel
from timiniprint.printing import PrintJobBuilder, PrintSettings
from timiniprint.protocol import (
    build_job,
    build_line_packets,
    build_print_payload,
    iter_job,
    iter_line_packets,
    iter_print_payload,
)


TEST_MODEL = PrinterModel(
    model_no="TEST",
    model=0,
    size=2,
    paper_size=384,
    print_size=384,
    one_length=8,
    head_name="TEST-",
    can_change_mtu=True,
    dev_dpi=200,
    img_print_speed=20,
    text_print_speed=20,
    img_mtu=183,
    new_compress=False,
    paper_num=2,
    interval_ms=4,
    thin_energy=9500,
    moderation_energy=10000,
    deepen_energy=10500,
    text_energy=10000,
    has_id=True,
    use_spp=True,
    new_format=False,
    can_print_label=True,
    label_value="1",
    back_paper_num=40,
    a4xii=False,
    add_mor_pix=False,
)


class StreamingParityTests(unittest.TestCase):
    def test_protocol_line_packets_parity(self) -> None:
        pixels = [
            1, 0, 1, 0, 1, 0, 1, 0,
            0, 1, 0, 1, 0, 1, 0, 1,
            1, 1, 0, 0, 1, 1, 0, 0,
            0, 0, 1, 1, 0, 0, 1, 1,
        ]
        legacy = build_line_packets(
            pixels=pixels,
            width=8,
            speed=20,
            compress=True,
            lsb_first=True,
            new_format=False,
            line_feed_every=2,
        )
        streaming = b"".join(
            iter_line_packets(
                pixels=pixels,
                width=8,
                speed=20,
                compress=True,
                lsb_first=True,
                new_format=False,
                line_feed_every=2,
            )
        )
        self.assertEqual(legacy, streaming)

    def test_protocol_payload_and_job_parity(self) -> None:
        pixels = [
            1, 1, 0, 0, 1, 1, 0, 0,
            0, 0, 1, 1, 0, 0, 1, 1,
            1, 0, 1, 0, 1, 0, 1, 0,
            0, 1, 0, 1, 0, 1, 0, 1,
        ]
        payload_legacy = build_print_payload(
            pixels=pixels,
            width=8,
            is_text=False,
            speed=20,
            energy=10000,
            compress=True,
            lsb_first=True,
            new_format=False,
        )
        payload_streaming = b"".join(
            iter_print_payload(
                pixels=pixels,
                width=8,
                is_text=False,
                speed=20,
                energy=10000,
                compress=True,
                lsb_first=True,
                new_format=False,
            )
        )
        self.assertEqual(payload_legacy, payload_streaming)

        job_legacy = build_job(
            pixels=pixels,
            width=8,
            is_text=False,
            speed=20,
            energy=10000,
            blackening=3,
            compress=True,
            lsb_first=True,
            new_format=False,
            feed_padding=12,
            dev_dpi=200,
        )
        job_streaming = b"".join(
            iter_job(
                pixels=pixels,
                width=8,
                is_text=False,
                speed=20,
                energy=10000,
                blackening=3,
                compress=True,
                lsb_first=True,
                new_format=False,
                feed_padding=12,
                dev_dpi=200,
            )
        )
        self.assertEqual(job_legacy, job_streaming)

    def test_print_job_builder_parity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            text_path = Path(tmp_dir) / "sample.txt"
            text_path.write_text("streaming parity\nwith text input\n", encoding="utf-8")
            builder = PrintJobBuilder(TEST_MODEL, PrintSettings(text_mode=True))
            legacy = builder.build_from_file(str(text_path))
            streaming = b"".join(builder.iter_from_file(str(text_path)))
        self.assertEqual(legacy, streaming)

    def test_cli_build_and_iter_parity(self) -> None:
        legacy = timini_cli.build_print_data(
            TEST_MODEL,
            path=None,
            text_mode=True,
            text_input="hello from streaming",
            text_wrap=True,
        )
        streaming = b"".join(
            timini_cli.iter_print_data(
                TEST_MODEL,
                path=None,
                text_mode=True,
                text_input="hello from streaming",
                text_wrap=True,
            )
        )
        self.assertEqual(legacy, streaming)


if __name__ == "__main__":
    unittest.main()
