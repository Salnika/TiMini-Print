from __future__ import annotations

import unittest

from timiniprint.transport.flow import iter_transfer_chunks


class TransferChunkTests(unittest.TestCase):
    def test_coalesces_small_packets_into_full_chunks(self) -> None:
        chunks = list(iter_transfer_chunks([b"ab", b"cde", b"", bytearray(b"f"), memoryview(b"ghijk")], 4))

        self.assertEqual(chunks, [b"abcd", b"efgh", b"ijk"])

    def test_splits_packets_larger_than_chunk(self) -> None:
        self.assertEqual(list(iter_transfer_chunks([b"abcdefghij"], 4)), [b"abcd", b"efgh", b"ij"])

    def test_preserves_stream_bytes(self) -> None:
        packets = [bytes([index]) * (index % 7 + 1) for index in range(50)]

        chunks = list(iter_transfer_chunks(packets, 180))

        self.assertEqual(b"".join(chunks), b"".join(packets))
        self.assertTrue(all(len(chunk) == 180 for chunk in chunks[:-1]))

    def test_rejects_non_bytes_and_invalid_chunk_size(self) -> None:
        with self.assertRaises(TypeError):
            list(iter_transfer_chunks(["text"], 4))
        with self.assertRaises(ValueError):
            list(iter_transfer_chunks([b"abc"], 0))


if __name__ == "__main__":
    unittest.main()
