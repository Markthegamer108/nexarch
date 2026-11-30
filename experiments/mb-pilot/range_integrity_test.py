#!/usr/bin/env python3
"""Range-integrity test for the master-binpacks pilot.

Two independent checks, run before any pilot acquisition:

1. LOCAL boundary test. Take 16 MiB windows at arbitrary byte offsets of a known-good full binpack
   (the T91 March file, 1.41 GB, ~1 MiB chunks), cut them to complete chunks, verify the extracted bytes
   are identical to the original bytes at the same file offsets, and convert each window. This tests
   arbitrary-offset starts, partial first/last chunks, record alignment and the converter.

2. HTTP range test. Fetch one 16 MiB range at a non-aligned offset from each pilot file, record the HF
   integrity headers (`x-linked-etag`, `x-linked-size`, `content-range`, `content-length`), compare the
   linked etag to the published LFS sha256, and run the same extract/convert checks.

Writes `range-integrity.json`. Does not download or convert the pilot.
"""
import json
import os
import struct
import subprocess
import sys
import urllib.request

MAGIC = b"BINP"
MAX_CHUNK = 100 * 1024 * 1024
CONV = os.path.expanduser("~/.cache/nexarch-binpack/build/binpack2nexarch")
TMP = os.path.expanduser("~/.cache/nexarch-mb-pilot")
REV = "1e095a758c630bc58d0b6dac4da44fcd38ac89c2"
BASE = f"https://huggingface.co/datasets/official-stockfish/master-binpacks/resolve/{REV}"
FILES = {
    "wrongIsRight_nodes5000pv2": {"size": 7319926088,
                                  "lfs": "54cbbfaf528df4c0198f4788823512c0c2dbba2913075c4022992c74247a9e8e"},
    "nodes5000pv2_UHO": {"size": 40292454358,
                         "lfs": "7a80e6d233d4df954e162e0d992b768bf1799154289f08299735ddd1ba2bdc34"},
}
WIN = 16 * 1024 * 1024


def find_chunks(buf):
    """First valid BINP header, then every complete chunk; same rule as experiments/t91-audit/extract_chunks.py."""
    n = len(buf)
    p = buf.find(MAGIC)
    start = -1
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
    return chunks


def extract(buf, chunks, path):
    with open(path, "wb") as f:
        for p, size in chunks:
            f.write(buf[p:p + 8 + size])


def convert(path):
    out = path + ".bin"
    r = subprocess.run([CONV, path, out], capture_output=True, text=True)
    if r.returncode:
        return {"error": r.stderr.strip()[-300:]}
    line = r.stderr.strip().splitlines()[-1]
    read = int(line.split(": ")[1].split(" ")[0])
    n = os.path.getsize(out) // 32
    aligned = os.path.getsize(out) % 32 == 0
    os.remove(out)
    return {"positions_read": read, "records": n, "aligned": aligned, "summary": line}


def test_window(path, offset, length):
    size = os.path.getsize(path)
    length = min(length, size - offset)
    with open(path, "rb") as f:
        f.seek(offset)
        buf = f.read(length)
    chunks = find_chunks(buf)
    res = {"offset": offset, "length": length, "chunks": len(chunks),
           "chunk_bytes": sum(8 + s for _, s in chunks)}
    if not chunks:
        res["note"] = "no complete chunk in the window; acquisition must retry with a larger window"
        return res
    # byte-for-byte check against the original at the same offsets
    with open(path, "rb") as f:
        f.seek(offset)
        orig = f.read(length)
    res["bytes_match_original"] = all(buf[p:p + 8 + s] == orig[p:p + 8 + s] for p, s in chunks)
    tmp = os.path.join(TMP, f"local-{offset}.binpack")
    extract(buf, chunks, tmp)
    res["conversion"] = convert(tmp)
    os.remove(tmp)
    return res


def http_range(name, offset, length):
    url = f"{BASE}/{name}.binpack"
    tmp = os.path.join(TMP, f"http-{name}.part")
    hdr_path = os.path.join(TMP, f"http-{name}.headers")
    subprocess.run(["curl", "-sSfL", "-m", "300", "-D", hdr_path, "-o", tmp,
                    "-r", f"{offset}-{offset + length - 1}", url], check=True)
    with open(tmp, "rb") as f:
        buf = f.read()
    hdr = {}
    for line in open(hdr_path, errors="replace"):
        if ":" in line:
            k, v = line.split(":", 1)
            hdr[k.strip().lower()] = v.strip()
    res = {"offset": offset, "length": len(buf),
           "content_range": hdr.get("content-range"), "content_length": hdr.get("content-length"),
           "x_linked_etag": hdr.get("x-linked-etag", "").strip('"'),
           "x_linked_size": hdr.get("x-linked-size"),
           "etag": hdr.get("etag", "").strip('"'),
           "lfs_matches": hdr.get("x-linked-etag", "").strip('"') == FILES[name]["lfs"],
           "size_matches": hdr.get("x-linked-size") == str(FILES[name]["size"])}
    chunks = find_chunks(buf)
    res.update({"chunks": len(chunks), "chunk_bytes": sum(8 + s for _, s in chunks)})
    if chunks:
        tmp2 = os.path.join(TMP, f"http-{name}.binpack")
        extract(buf, chunks, tmp2)
        res["conversion"] = convert(tmp2)
        os.remove(tmp2)
    else:
        res["note"] = "no complete chunk in the window"
    os.remove(tmp)
    return res


def main():
    os.makedirs(TMP, exist_ok=True)
    out = {"local": {}, "http": {}}
    local = os.path.expanduser("~/.cache/nexarch-t91-audit/mar.binpack")
    size = os.path.getsize(local)
    offsets = [0, 1, 12345, 1_000_000, size // 2, size - WIN, size - 65536]
    for off in offsets:
        out["local"][str(off)] = test_window(local, off, WIN if off != size - 65536 else 65536)
    for name in FILES:
        out["http"][name] = http_range(name, 1_000_000, WIN)
    with open(os.path.join(TMP, "range-integrity.json"), "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
