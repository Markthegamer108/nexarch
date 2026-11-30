#!/usr/bin/env python3
"""Approved 32 MiB wrongIsRight top-up for G2.

Two 16 MiB ranges at size x 2/32 and size x 30/32, with the same integrity checks as G1: HF LFS metadata,
content-range, complete-chunk parsing, byte alignment and a test conversion. The chunks are appended to the
G1 combined wrongIsRight range file; `topup-manifest.json` records both ranges and the new combined hash.
"""
import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from range_integrity_test import BASE, FILES, REV, WIN, find_chunks  # noqa: E402

NAME = "wrongIsRight_nodes5000pv2"
OUT = os.path.expanduser("~/.cache/nexarch-mb-pilot/g1")
TMP = os.path.expanduser("~/.cache/nexarch-mb-pilot/tmp")
CONV = os.path.expanduser("~/.cache/nexarch-binpack/build/binpack2nexarch")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def headers(path):
    h = {}
    for line in open(path, errors="replace"):
        if ":" in line:
            k, v = line.split(":", 1)
            h[k.strip().lower()] = v.strip()
    return h


def convert_count(path):
    out = os.path.join(TMP, "probe.bin")
    r = subprocess.run([CONV, path, out], capture_output=True, text=True)
    if r.returncode:
        return {"error": r.stderr.strip()[-300:]}
    line = r.stderr.strip().splitlines()[-1]
    read = int(line.split(": ")[1].split(" ")[0])
    size = os.path.getsize(out)
    os.remove(out)
    return {"positions_read": read, "aligned": size % 32 == 0, "summary": line}


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(TMP, exist_ok=True)
    meta = FILES[NAME]
    url = f"{BASE}/{NAME}.binpack"
    combined = os.path.join(OUT, f"g1-{NAME}.binpack")
    before = {"bytes": os.path.getsize(combined), "sha256": sha256(combined)}
    ranges = []
    with open(combined, "ab") as comb:
        for num in (2, 30):
            off = meta["size"] * num // 32
            part = os.path.join(OUT, f"{NAME}-topup{num:02d}.part")
            hdr = os.path.join(OUT, f"{NAME}-topup{num:02d}.headers")
            if not os.path.exists(part) or os.path.getsize(part) != WIN:
                subprocess.run(["curl", "-sSfL", "-m", "600", "-D", hdr, "-o", part,
                                "-r", f"{off}-{off + WIN - 1}", url], check=True)
            with open(part, "rb") as f:
                buf = f.read()
            h = headers(hdr)
            chunks = find_chunks(buf)
            if not chunks:
                ranges.append({"num": num, "offset": off, "error": "no complete chunk"})
                continue
            for p, s in chunks:
                comb.write(buf[p:p + 8 + s])
            chunk_file = os.path.join(TMP, f"topup{num:02d}.binpack")
            with open(chunk_file, "wb") as f:
                for p, s in chunks:
                    f.write(buf[p:p + 8 + s])
            conv = convert_count(chunk_file)
            os.remove(chunk_file)
            expect_cr = f"bytes {off}-{off + len(buf) - 1}/{meta['size']}"
            ranges.append({"num": num, "offset": off, "bytes": len(buf),
                           "content_range": h.get("content-range"),
                           "content_range_ok": h.get("content-range") == expect_cr,
                           "content_length": h.get("content-length"),
                           "content_length_ok": h.get("content-length") == str(len(buf)),
                           "x_linked_etag": h.get("x-linked-etag", "").strip('"'),
                           "lfs_matches": h.get("x-linked-etag", "").strip('"') == meta["lfs"],
                           "x_linked_size": h.get("x-linked-size"),
                           "size_matches": h.get("x-linked-size") == str(meta["size"]),
                           "chunks": len(chunks), "chunk_bytes": sum(8 + s for _, s in chunks),
                           "part_sha256": sha256(part), "conversion": conv})
            print(f"topup {num}/32 off {off:,} chunks {len(chunks)} pos {conv.get('positions_read')} "
                  f"hdr {ranges[-1]['content_range_ok'] and ranges[-1]['lfs_matches']}", flush=True)
    after = {"bytes": os.path.getsize(combined), "sha256": sha256(combined),
             "conversion": convert_count(combined)}
    manifest = {"revision": REV, "range_bytes": WIN, "name": NAME, "ranges": ranges,
                "combined_before": before, "combined_after": after}
    with open(os.path.join(OUT, "topup-manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
