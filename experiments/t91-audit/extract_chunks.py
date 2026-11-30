#!/usr/bin/env python3
"""Cut the complete binpack chunks out of an arbitrary byte range of a binpack file.

usage: extract_chunks.py RANGE_FILE OUT_FILE

A binpack is a sequence of chunks, each an 8-byte header (b"BINP" + little-endian uint32 payload
size) followed by the payload. The writer only starts a new chunk at the start of a new game chain
(nnue-pytorch binpack.h, CompressedTrainingDataEntryWriter::addTrainingDataEntry), so every complete
chunk decodes on its own and concatenated chunks form a valid binpack.

The first header is accepted only if the header it points to is also a b"BINP" header, so a random
b"BINP" inside compressed data is not mistaken for a chunk start. Prints one JSON line.
"""
import json
import struct
import sys

MAGIC = b"BINP"
MAX_CHUNK = 100 * 1024 * 1024  # binpack.h maxChunkSize


def main():
    src, dst = sys.argv[1], sys.argv[2]
    with open(src, "rb") as f:
        buf = f.read()
    n = len(buf)
    start = -1
    p = buf.find(MAGIC)
    while p != -1:
        if p + 8 <= n:
            size = struct.unpack_from("<I", buf, p + 4)[0]
            q = p + 8 + size
            if 0 < size <= MAX_CHUNK and q + 4 <= n and buf[q:q + 4] == MAGIC:
                start = p
                break
        p = buf.find(MAGIC, p + 1)
    chunks = []
    p = start
    while p != -1 and p + 8 <= n and buf[p:p + 4] == MAGIC:
        size = struct.unpack_from("<I", buf, p + 4)[0]
        if size == 0 or size > MAX_CHUNK or p + 8 + size > n:
            break
        chunks.append((p, size))
        p += 8 + size
    with open(dst, "wb") as out:
        for p, size in chunks:
            out.write(buf[p:p + 8 + size])
    print(json.dumps({"range_bytes": n, "first_header": start, "chunks": len(chunks),
                      "chunk_bytes": sum(8 + s for _, s in chunks)}))


if __name__ == "__main__":
    main()
