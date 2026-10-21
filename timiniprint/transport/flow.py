from __future__ import annotations

from typing import Iterable, Iterator, Union

# How long a transport waits for the printer to lift a "pause" before giving up.
FLOW_CONTROL_TIMEOUT_S = 30.0
# How long to wait for the printer to report that it reached the end of a job.
END_OF_JOB_TIMEOUT_S = 10.0

BytesLike = Union[bytes, bytearray, memoryview]


def iter_transfer_chunks(data_chunks: Iterable[BytesLike], chunk_size: int) -> Iterator[bytes]:
    """Re-slice a stream of packets into writes of chunk_size bytes (the last one may be shorter).

    Protocol packets are much smaller than the transport MTU (one per raster line),
    so they are coalesced instead of being written one by one.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be >= 1")
    pending = bytearray()
    for data in data_chunks:
        if not data:
            continue
        if not isinstance(data, (bytes, bytearray, memoryview)):
            raise TypeError(f"Expected bytes-like chunk, got {type(data).__name__}")
        pending += data
        offset = 0
        while len(pending) - offset >= chunk_size:
            yield bytes(pending[offset : offset + chunk_size])
            offset += chunk_size
        if offset:
            del pending[:offset]
    if pending:
        yield bytes(pending)
