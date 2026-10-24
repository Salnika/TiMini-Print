// Port of iter_transfer_chunks (timiniprint/transport/flow.py).

/**
 * Re-slices packets into writes of `chunkSize` bytes (the last one may be shorter).
 * Packets are much smaller than a BLE write (one per raster line), so they are coalesced.
 */
export function* iterTransferChunks(packets: Iterable<Uint8Array>, chunkSize: number): Generator<Uint8Array> {
  if (!Number.isInteger(chunkSize) || chunkSize < 1) {
    throw new RangeError('chunkSize must be an integer >= 1');
  }
  let pending = new Uint8Array(chunkSize);
  let filled = 0;
  for (const packet of packets) {
    let offset = 0;
    while (offset < packet.length) {
      const count = Math.min(chunkSize - filled, packet.length - offset);
      pending.set(packet.subarray(offset, offset + count), filled);
      filled += count;
      offset += count;
      if (filled === chunkSize) {
        yield pending;
        pending = new Uint8Array(chunkSize);
        filled = 0;
      }
    }
  }
  if (filled > 0) {
    yield pending.slice(0, filled);
  }
}
