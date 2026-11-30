#!/usr/bin/env python3
"""G1 acquisition for the master-binpacks pilot.

Downloads the 32 approved 16 MiB ranges (16 per file), verifies the HF integrity headers, the chunk
structure and a test conversion of every range, and writes `g1-manifest.json`. It does **not** convert or
deduplicate the pilot: the per-range conversion is only the range-integrity check.

Run from the repository root. Outputs go to `~/.cache/nexarch-mb-pilot/g1/`.
"""
import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from range_integrity_test import BASE, FILES, REV, WIN, find_chunks  # noqa: E402

OUT = os.path.expanduser("~/.cache/nexarch-mb-pilot/g1")
CONV = os.path.expanduser("~/.cache/nexarch-binpack/build/binpack2nexarch")
TMP = os.path.expanduser("~/.cache/nexarch-mb-pilot/tmp")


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
    manifest = {"revision": REV, "range_bytes": WIN, "files": {}}
    for name, meta in FILES.items():
        url = f"{BASE}/{name}.binpack"
        ranges = []
        combined = os.path.join(OUT, f"g1-{name}.binpack")
        with open(combined, "wb") as comb:
            for k in range(16):
                off = meta["size"] * (2 * k + 1) // 32
                part = os.path.join(OUT, f"{name}-r{k:02d}.part")
                hdr = os.path.join(OUT, f"{name}-r{k:02d}.headers")
                if not os.path.exists(part) or os.path.getsize(part) != WIN:
                    subprocess.run(["curl", "-sSfL", "-m", "600", "-D", hdr, "-o", part,
                                    "-r", f"{off}-{off + WIN - 1}", url], check=True)
                with open(part, "rb") as f:
                    buf = f.read()
                h = headers(hdr)
                chunks = find_chunks(buf)
                if not chunks:
                    ranges.append({"k": k, "offset": off, "error": "no complete chunk"})
                    continue
                for p, s in chunks:
                    comb.write(buf[p:p + 8 + s])
                chunk_file = os.path.join(TMP, f"{name}-r{k:02d}.binpack")
                with open(chunk_file, "wb") as f:
                    for p, s in chunks:
                        f.write(buf[p:p + 8 + s])
                conv = convert_count(chunk_file)
                os.remove(chunk_file)
                expect_cr = f"bytes {off}-{off + len(buf) - 1}/{meta['size']}"
                ranges.append({
                    "k": k, "offset": off, "bytes": len(buf),
                    "content_range": h.get("content-range"), "content_range_ok": h.get("content-range") == expect_cr,
                    "content_length": h.get("content-length"), "content_length_ok": h.get("content-length") == str(len(buf)),
                    "x_linked_etag": h.get("x-linked-etag", "").strip('"'),
                    "lfs_matches": h.get("x-linked-etag", "").strip('"') == meta["lfs"],
                    "x_linked_size": h.get("x-linked-size"), "size_matches": h.get("x-linked-size") == str(meta["size"]),
                    "chunks": len(chunks), "chunk_bytes": sum(8 + s for _, s in chunks),
                    "part_sha256": sha256(part), "conversion": conv})
                print(f"{name} r{k:02d} off {off:,} chunks {len(chunks)} "
                      f"pos {conv.get('positions_read')} hdr {ranges[-1]['content_range_ok'] and ranges[-1]['lfs_matches']}",
                      flush=True)
        total = convert_count(combined)
        manifest["files"][name] = {"size": meta["size"], "lfs": meta["lfs"],
                                   "ranges": ranges, "combined": combined,
                                   "combined_sha256": sha256(combined),
                                   "combined_bytes": os.path.getsize(combined),
                                   "combined_conversion": total}
        print(f"{name}: {len(ranges)} ranges, {total}", flush=True)
    with open(os.path.join(OUT, "g1-manifest.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    print("wrote", os.path.join(OUT, "g1-manifest.json"))


if __name__ == "__main__":
    main()
