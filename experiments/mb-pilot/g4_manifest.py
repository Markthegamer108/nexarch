#!/usr/bin/env python3
"""G4: write the fixed, content-addressed manifest of the approved 100M-position master-binpacks pilot mixture.

usage: g4_manifest.py REPO_DIR PILOT_CACHE_DIR AUDIT_WORK_DIR OUT_JSON

Pins the two calibrated G3 shards (60,000,000 wrongIsRight + 40,000,000 nodes5000) by full SHA-256, byte size and
record count, with their calibration identifiers, source provenance, lineage and the G1/G2/G3 evidence files.
- The shards are only read: nothing is resampled, reordered, regenerated, relabelled or recalibrated.
- Every referenced file is hashed now. Where an earlier gate recorded a hash, the record is named in
  `recorded_in` (file + JSON path, or a sha256sums.txt entry) and must be equal, otherwise nothing is written.
  Hashes recorded here for the first time carry `first_recorded: "G4"`.
- `mixture_id` = SHA-256 of a canonical string (one line per shard: source, records, sha256), so it identifies
  the mixture independently of this file's formatting.
- The manifest is written once (an existing file is never overwritten) and made read-only.
Verification is a separate script, g4_verify.py, which reads only this manifest and the files it names.
"""
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys

SOURCES = [("wrongIsRight_nodes5000pv2", "pilot-wrongIsRight-60M.calibrated.bin", 60_000_000, "3/5"),
           ("nodes5000pv2_UHO", "pilot-nodes5000-40M.calibrated.bin", 40_000_000, "2/5")]
TOTAL = 100_000_000
RECORD_BYTES = 32
ID_PREFIX = "nexarch-mb-pilot-mixture/1\n"
MP = "experiments/mb-pilot"
G1M, TOP = f"{MP}/g1-manifest.json", f"{MP}/topup-manifest.json"
BUILD, SEL, VER = f"{MP}/g2/build.json", f"{MP}/g2/select.json", f"{MP}/g2/verify.json"
G3C, G3A, G3M = f"{MP}/g3/g3-calibration.json", f"{MP}/g3/g3-anomalies.json", f"{MP}/g3/pilot-manifest.json"
SPOT = f"{MP}/g3/spot/g3-spot-check.json"
CSEL, CSUMS = "experiments/mb-calibration/selection.json", "experiments/mb-calibration/sha256sums.txt"
PSUMS = f"{MP}/sha256sums.txt"  # written at the close of G3
TOOLS = ["tools/rescale_scores.py", "tools/grade.py", "tools/relabel_ensemble.py", "tools/binpack/binpack2nexarch.cpp",
         "tools/binpack/build.sh"]


def sha256(path, block=1 << 24):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(block), b""):
            h.update(b)
    return h.hexdigest()


def git_blob(path):
    data = open(path, "rb").read()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


class Builder:
    def __init__(self, repo):
        self.repo = os.path.abspath(repo)
        self.json = {}
        self.refs = 0
        self.cross_checked = 0

    def abs(self, p):
        return p if os.path.isabs(p) else os.path.join(self.repo, p)

    def rel(self, p):
        ap = os.path.abspath(self.abs(p))
        r = os.path.relpath(ap, self.repo)
        return ap if r.startswith("..") else r

    def load(self, f):
        if f not in self.json:
            self.json[f] = json.load(open(self.abs(f)))
        return self.json[f]

    def recorded(self, r):
        if "json_path" in r:
            d = self.load(r["file"])
            for k in r["json_path"]:
                d = d[k]
            return d
        for line in open(self.abs(r["file"])):
            h, _, name = line.rstrip("\n").partition("  ")
            if name == r["sha256sums_name"]:
                return h
        raise SystemExit(f"{r['sha256sums_name']} not listed in {r['file']}")

    def ref(self, path, recorded_in=(), **extra):
        ap = self.abs(path)
        h = sha256(ap)
        d = {"path": self.rel(ap), "bytes": os.path.getsize(ap), "sha256": h}
        for r in recorded_in:
            v = self.recorded(r)
            if v != h:
                raise SystemExit(f"{path}: sha256 {h} differs from the earlier record {r}: {v}")
            self.cross_checked += 1
        if recorded_in:
            d["recorded_in"] = list(recorded_in)
        else:
            d["first_recorded"] = "G4"
        d.update(extra)
        self.refs += 1
        return d


def kept(summary):
    return int(re.search(r"(\d+) kept", summary).group(1))


def main():
    repo, cache, audit, out = sys.argv[1:5]
    if os.path.exists(out):
        raise SystemExit(f"{out} exists: the manifest is immutable and is never overwritten")
    B = Builder(repo)
    g1, top, build, sel, ver = (B.load(f) for f in (G1M, TOP, BUILD, SEL, VER))
    g3c, g3a, g3m, spot = (B.load(f) for f in (G3C, G3A, G3M, SPOT))
    if not (ver["all_checks_pass"] and g3m["all_rehash_checks_pass"] and spot["gate"]["pass_population"]):
        raise SystemExit("an earlier gate's recorded checks do not all pass")

    tools = {t: B.ref(t, recorded_in=[{"file": G3M, "json_path": ["tools", t, "sha256"]}],
                      git_blob_HEAD=g3m["tools"][t]["git_blob_HEAD"]) for t in TOOLS}
    for t, d in tools.items():
        if git_blob(B.abs(t)) != d["git_blob_HEAD"]:
            raise SystemExit(f"{t} differs from the recorded HEAD blob")
    conv = dict(g3m["converter"])
    conv["binary"] = B.ref(conv.pop("binary"), recorded_in=[{"file": G3M, "json_path": ["converter", "binary_sha256"]}])
    conv.pop("binary_sha256")
    conv["source_file"] = conv.pop("source")
    engine = B.ref("engines/bin/stockfish", recorded_in=[{"file": CSUMS, "sha256sums_name": "engines/bin/stockfish"}])
    grader_cfg = B.ref("experiments/mb-calibration/referee-sf19.json",
                       recorded_in=[{"file": CSUMS, "sha256sums_name": "experiments/mb-calibration/referee-sf19.json"}])

    shards, id_lines = [], []
    for name, fname, n, frac in SOURCES:
        path = os.path.join(cache, "g3", fname)
        if os.path.getsize(path) != n * RECORD_BYTES:
            raise SystemExit(f"{path}: size is not {n} records")
        st = os.stat(path)
        pinned = B.ref(path, recorded_in=[{"file": G3C, "json_path": ["sources", name, "output_sha256"]},
                                          {"file": G3M, "json_path": ["shards", name, "sha256"]}])
        s3 = g3m["shards"][name]
        c3 = g3c["sources"][name]
        cal_file = f"experiments/mb-calibration/calibration-{name}.json"
        cal = B.load(cal_file)
        marker_path = path + ".rescaled"
        marker_text = open(marker_path).read().rstrip("\n")
        if marker_text != cal["source"] or marker_text != c3["marker"]:
            raise SystemExit(f"{marker_path}: marker does not name the calibration source")
        calibration = {
            "table": B.ref(cal_file, recorded_in=[{"file": CSUMS, "sha256sums_name": cal_file},
                                                  {"file": G3M, "json_path": ["shards", name, "calibration", "sha256"]}],
                           points=len(cal["x_cp_stm"]), x_range_cp_stm=cal["x_range"],
                           p_range=[cal["p_stm"][0], cal["p_stm"][-1]], source=cal["source"]),
            "fit_sample": B.ref(cal["sample"], recorded_in=[{"file": cal_file, "json_path": ["sample_sha256"]},
                                                            {"file": CSEL, "json_path": ["files", name, "output_sha256"]},
                                                            {"file": CSUMS, "sha256sums_name": cal["sample"]}],
                                records=B.load(CSEL)["files"][name]["selected"]),
            "fit_sample_source": B.ref(os.path.join(audit, f"mb-{name}.bin"),
                                       recorded_in=[{"file": CSEL, "json_path": ["files", name, "source_sha256"]}],
                                       records=B.load(CSEL)["files"][name]["source_records"]),
            "grader": {"engine": engine, "config": grader_cfg, "tool": "tools/grade.py",
                       "search": "go nodes 20000, 1 thread, 16 MB hash"},
            "method": "label -> mean SF19 win probability per label bin (41 bins, PAVA, logit-linear end extension); "
                      "accepted before G2, applied unchanged in G3",
            "applied": {"tool": "tools/rescale_scores.py", "command": c3["tool_command"],
                        "marker": B.ref(marker_path, text=marker_text),
                        "calibrated_range_cp_stm": c3["mapping"]["calibrated_range"],
                        "g3_checks": c3["checks"], "g3_all_records_valid": c3["all_records_valid"]},
        }
        ranges = []
        for i, r in enumerate(g1["files"][name]["ranges"]):
            ranges.append({"kind": "g1", "k": r["k"], "offset": r["offset"], "content_range": r["content_range"],
                           "chunks": r["chunks"], "positions_read": r["conversion"]["positions_read"],
                           "kept": kept(r["conversion"]["summary"]),
                           **B.ref(os.path.join(cache, "g1", f"{name}-r{r['k']:02d}.part"),
                                   recorded_in=[{"file": G1M, "json_path": ["files", name, "ranges", i, "part_sha256"]}])})
        if top["name"] == name:
            for i, r in enumerate(top["ranges"]):
                ranges.append({"kind": "topup", "k": i, "offset": r["offset"], "content_range": r["content_range"],
                               "chunks": r["chunks"], "positions_read": r["conversion"]["positions_read"],
                               "kept": kept(r["conversion"]["summary"]),
                               **B.ref(os.path.join(cache, "g1", f"{name}-topup{r['num']:02d}.part"),
                                       recorded_in=[{"file": TOP, "json_path": ["ranges", i, "part_sha256"]}])})
            rf_rec = [{"file": TOP, "json_path": ["combined_after", "sha256"]}]
        else:
            rf_rec = [{"file": G1M, "json_path": ["files", name, "combined_sha256"]}]
        rf_rec.append({"file": G3M, "json_path": ["shards", name, "range_file", "sha256"]})
        provenance = {
            "dataset": g3m["dataset"], "revision": g3m["revision"], "licence": g3m["licence"],
            "source_file": s3["source"],
            "byte_ranges": ranges,
            "range_file": B.ref(s3["range_file"]["path"], recorded_in=rf_rec, conversion=s3["range_file"]["conversion"]),
            "conversion_output": B.ref(s3["conversion_output"]["path"],
                                       recorded_in=[{"file": BUILD, "json_path": ["inputs", name, "sha256"]}],
                                       records=s3["conversion_output"]["records"]),
            "counts": s3["counts"],
        }
        idx_path = s3["selection"]["selected_idx"]
        lineage = {
            "g2_output": B.ref(s3["selection"]["g2_output"],
                               recorded_in=[{"file": SEL, "json_path": ["outputs", name, "sha256"]}],
                               records=sel["outputs"][name]["records"],
                               note="raw-score shard; the pinned shard differs from it only in the score bytes 24-25"),
            "selected_idx": B.ref(idx_path, recorded_in=[{"file": G3M, "json_path": ["shards", name, "selection", "selected_idx_sha256"]}],
                                  note="index of every shard record in conversion_output (strictly increasing)"),
            "selected_rows": B.ref(idx_path.replace("selected-idx-", "selected-rows-"),
                                   note="row of every shard record in the G2 dedup index"),
            "paired_scores": B.ref(c3["paired_scores"], recorded_in=[{"file": G3C, "json_path": ["sources", name, "paired_scores_sha256"]}],
                                   note="raw_white and calibrated_white, aligned record by record with the shard"),
        }
        shards.append({"source": name, "file": fname, "path": pinned["path"], "records": n, "bytes": pinned["bytes"],
                       "sha256": pinned["sha256"], "recorded_in": pinned["recorded_in"],
                       "fraction_of_mixture": frac,
                       "labels": "calibrated (G3): int16 centipawns from White's view at bytes 24-25",
                       "observed_stat": {"mtime_utc": datetime.datetime.fromtimestamp(st.st_mtime, datetime.timezone.utc).isoformat(),
                                         "inode": st.st_ino, "mode": oct(st.st_mode & 0o777)},
                       "selection": {"rule": s3["selection"]["rule"], "target": n,
                                     "unique_new_available": s3["counts"]["unique_new"]},
                       "calibration": calibration, "provenance": provenance, "lineage": lineage})
        id_lines.append(f"{name} {n} {pinned['sha256']}\n")

    if sum(s["records"] for s in shards) != TOTAL:
        raise SystemExit("shard records do not sum to 100,000,000")
    head_blob = subprocess.run(["git", "-C", B.repo, "rev-parse", "HEAD:openings/uho-8mvs.epd"], capture_output=True,
                               text=True, check=True).stdout.strip()
    if git_blob(B.abs("openings/uho-8mvs.epd")) != head_blob:
        raise SystemExit("openings/uho-8mvs.epd differs from HEAD")
    shared = {
        "dedup_index": {k: B.ref(os.path.join(cache, "g2", "U", f"{k}.bin"),
                                 recorded_in=[{"file": BUILD, "json_path": ["U_sha256", k]}]) for k in build["U_sha256"]},
        "dedup_index_meta": B.ref(os.path.join(cache, "g2", "U", "meta.json"), groups=build["groups"]["groups"]),
        "corpus_hit_bits": {lab: B.ref(os.path.join(cache, "g2", "corpus", f"{lab}.hit.bits"),
                                       corpus_records=v["records"], rows_hit=v["rows_hit"])
                            for lab, v in sel["corpus_sources"].items()},
        "uho_book": B.ref("openings/uho-8mvs.epd", git_blob_HEAD=head_blob,
                          positions=build["uho_book"]["positions"], matched_in_pilot=build["uho_book"]["rows_matched"]),
    }
    evidence = []
    for top_dir in (MP, "experiments/mb-calibration"):
        for root, dirs, files in os.walk(B.abs(top_dir)):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not (root == B.abs(MP) and d == "g4"))
            for f in sorted(files):
                rp = B.rel(os.path.join(root, f))
                if rp in (PSUMS, CSUMS) or (root == B.abs(MP) and f.startswith("g4_")):
                    continue
                rec = [{"file": CSUMS if top_dir != MP else PSUMS, "sha256sums_name": rp}]
                evidence.append(B.ref(rp, recorded_in=rec))
    evidence.append(B.ref(CSUMS))

    mixture_id = hashlib.sha256((ID_PREFIX + "".join(id_lines)).encode()).hexdigest()
    M = {
        "schema": "nexarch-pilot-mixture-manifest/1",
        "name": "gen5-master-binpacks-pilot-100M",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
        "created_by": f"{MP}/g4_manifest.py",
        "created_by_sha256": sha256(os.path.abspath(__file__)),
        "scope": "Pins data only. It does not configure, launch or approve any training.",
        "mixture_id": mixture_id,
        "mixture_id_definition": "sha256 of 'nexarch-mb-pilot-mixture/1\\n' followed by one line per shard, in "
                                 "manifest order: '<source> <records> <sha256>\\n'",
        "mixture": {
            "total_records": TOTAL, "total_bytes": TOTAL * RECORD_BYTES,
            "shards_in_order": [s["source"] for s in shards],
            "split": {s["source"]: {"records": s["records"], "fraction": s["fraction_of_mixture"]} for s in shards},
            "approved_split": "60/40 wrongIsRight/nodes5000 (plan §1)",
            "order": "each shard as stored (G2 raw-file order); no resampling, reordering or weighting",
            "positions": "100,000,000 distinct positions; none in both shards, none in the 2,042,685,943-position "
                         "corpus or the two h1024 extra self-play sets, none in the UHO 8-move book (G2)",
            "use": "uniform per-position sampling, each position at most once per epoch, no repetition, no upweighting "
                   "(plan §6)",
            "dose_context": {**sel["mixture"], "pilot_share_exact": f"{TOTAL}/{sel['mixture']['total']}",
                             "source": f"{SEL} 'mixture'",
                             "note": "the corpus side is defined by count only; its files are not pinned by this manifest"},
        },
        "record_format": {
            "record_bytes": RECORD_BYTES,
            "fields": [["occ", "<u8", 0], ["pcs", "u1[16]", 8], ["score", "<i2", 24], ["result", "u1", 26],
                       ["stm", "u1", 27], ["fullmove", "<u2", 28], ["halfmove", "u1", 30], ["spare", "u1", 31]],
            "position": "occupancy bitboard + 4-bit piece codes in square order, unused nibbles zero; stm 0 White, 1 Black",
            "score": "calibrated centipawns, White's view",
            "result": "game result, White's view: 0 Black win, 1 draw, 2 White win",
        },
        "shards": shards,
        "shared_lineage": shared,
        "converter": conv,
        "tools": tools,
        "gate_evidence": {
            "G2": {"verify": VER, "all_checks_pass": ver["all_checks_pass"], "selection": SEL,
                   "shortfall": sel["shortfall"]},
            "G3": {"calibration": G3C, "anomalies": G3A, "provenance_manifest": G3M,
                   "all_rehash_checks_pass": g3m["all_rehash_checks_pass"], "spot_check": SPOT,
                   "spot_check_gate": spot["gate"]},
        },
        "evidence": evidence,
        "unpinned_documents": [
            {"document": "experiments/GEN5-MB-PILOT-PLAN.md", "note": "living plan; referenced by path only"},
            {"document": "experiments/GEN5-MB-PREACQUISITION-AUDIT.md", "note": "source-selection audit; referenced by path only"},
            {"document": "experiments/GEN5-NEXT-DATA-SOURCES.md", "note": "source ranking; referenced by path only"},
        ],
        "counts_of_references": {"hashed_files": B.refs, "earlier_records_cross_checked": B.cross_checked},
    }
    with open(out, "x") as f:
        json.dump(M, f, indent=1)
        f.write("\n")
    os.chmod(out, 0o444)
    print(json.dumps({"manifest": out, "manifest_sha256": sha256(out), "mixture_id": mixture_id,
                      "hashed_files": B.refs, "earlier_records_cross_checked": B.cross_checked,
                      "shards": [(s["file"], s["records"], s["sha256"]) for s in shards]}, indent=1))


if __name__ == "__main__":
    main()
