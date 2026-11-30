#!/usr/bin/env python3
"""Shared code for G2 (deduplication) of the master-binpacks pilot.

Canonical position
    The 24 placement bytes of a Nexarch record (occupancy bitboard + piece nibbles in square order) with the
    unused nibbles forced to zero, plus the side-to-move byte. Castling and en passant are not part of the
    key, as in tools/audit_holdout.py. It is held exactly as three little-endian 64-bit words and one byte,
    (w0, w1, w2, stm): w0 is the occupancy bitboard, w1/w2 the 16 piece-nibble bytes. Two positions are the
    same if and only if these four values are equal. Nothing here is a hash.

128-bit index key
    (h1, h2): h1 is the audit fingerprint mix (tools/audit_holdout.py) of the canonical words, h2 a chained
    splitmix64 of the same words. The key is only used to find candidates; every candidate is confirmed by
    comparing the canonical words, so a hash collision can never merge two different positions.
"""
import hashlib
import resource
import threading

import numpy as np

RECORD = np.dtype([
    ("occ", "<u8"), ("pcs", "u1", (16,)), ("score", "<i2"), ("result", "u1"),
    ("stm", "u1"), ("fullmove", "<u2"), ("halfmove", "u1"), ("spare", "u1"),
])
ENTRY = np.dtype([("h1", "<u8"), ("h2", "<u8"), ("src", "u1"), ("idx", "<u4")])  # 21 bytes, packed
SOURCES = {0: "wrongIsRight_nodes5000pv2", 1: "nodes5000pv2_UHO"}
U64 = np.uint64

# KEEP[k] masks the 16 piece bytes of a k-piece record: byte j holds nibbles 2j (low) and 2j+1 (high).
KEEP = np.zeros((33, 16), np.uint8)
for _k in range(33):
    for _j in range(16):
        KEEP[_k, _j] = 0xFF if _k >= 2 * _j + 2 else (0x0F if _k == 2 * _j + 1 else 0x00)


def canonical(rec):
    """Canonical words of an array of records.

    Returns w0, w1, w2 (uint64), stm (uint8), dirty (padding nibbles were not zero), bad (more than 32 pieces).
    """
    occ = np.ascontiguousarray(rec["occ"]).astype(U64, copy=False)
    k = np.bitwise_count(occ)
    bad = k > 32
    pcs = np.ascontiguousarray(rec["pcs"])
    clean = pcs & KEEP[np.minimum(k, 32)]
    dirty = (clean != pcs).any(axis=1)
    words = clean.view("<u8").reshape(-1, 2)
    return occ, words[:, 0].copy(), words[:, 1].copy(), np.ascontiguousarray(rec["stm"]).astype(np.uint8), dirty, bad


def _splitmix(x):
    z = x + U64(0x9E3779B97F4A7C15)
    z = (z ^ (z >> U64(30))) * U64(0xBF58476D1CE4E5B9)
    z = (z ^ (z >> U64(27))) * U64(0x94D049BB133111EB)
    return z ^ (z >> U64(31))


def keys128(w0, w1, w2, stm):
    """128-bit index key (h1, h2) of canonical words."""
    with np.errstate(over="ignore"):
        s = stm.astype(U64)
        h1 = w0 ^ (w1 * U64(0x9E3779B97F4A7C15))
        h1 ^= w2 * U64(0xD6E8FEB86659FD93)
        h1 ^= s * U64(0xC2B2AE3D27D4EB4F)
        h1 ^= h1 >> U64(31)
        h1 *= U64(0xBF58476D1CE4E5B9)
        h1 ^= h1 >> U64(27)
        t = _splitmix(w0 ^ U64(0x243F6A8885A308D3))
        t = _splitmix(t ^ w1)
        t = _splitmix(t ^ w2)
        h2 = _splitmix(t ^ (s * U64(0x13198A2E03707344) + U64(0xA4093822299F31D0)))
    return h1, h2


def expand_ranges(left, right):
    """For candidate i with table range [left[i], right[i]) return (candidate index, table position) pairs."""
    lengths = (right - left).astype(np.int64)
    total = int(lengths.sum())
    cand = np.repeat(np.arange(len(lengths)), lengths)
    first = np.repeat(np.cumsum(lengths) - lengths, lengths)
    pos = np.repeat(left.astype(np.int64), lengths) + (np.arange(total) - first)
    starts = np.cumsum(lengths) - lengths
    return cand, pos, starts


def sha256(path, block=1 << 24):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(block), b""):
            h.update(b)
    return h.hexdigest()


def proc_status():
    out = {}
    with open("/proc/self/status") as f:
        for line in f:
            key, _, val = line.partition(":")
            if key in ("VmHWM", "VmRSS", "RssAnon", "RssFile", "RssShmem"):
                out[key] = int(val.split()[0]) * 1024
    return out


class Monitor:
    """Samples this process's RSS (total and anonymous) every `period` seconds; reports the peaks.

    VmHWM is the kernel's own peak-RSS counter (includes file-backed pages such as memory-mapped tables,
    which several processes share); RssAnon is the private heap. Both are reported.
    """

    def __init__(self, period=0.5):
        self.period = period
        self.peak_rss = 0
        self.peak_anon = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self):
        while not self._stop.wait(self.period):
            st = proc_status()
            self.peak_rss = max(self.peak_rss, st.get("VmRSS", 0))
            self.peak_anon = max(self.peak_anon, st.get("RssAnon", 0))

    def stop(self):
        self._stop.set()
        self._t.join()
        st = proc_status()
        return {"vm_hwm_bytes": st.get("VmHWM", 0),
                "peak_rss_sampled_bytes": max(self.peak_rss, st.get("VmRSS", 0)),
                "peak_anon_sampled_bytes": max(self.peak_anon, st.get("RssAnon", 0)),
                "ru_maxrss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024}
