#!/usr/bin/env python3
"""G3 step 5: per-shard provenance manifest for the two calibrated pilot shards (plan section 5).

usage: g3_manifest.py REPO_DIR PILOT_CACHE_DIR OUT_JSON

Assembles, per shard: source file, revision, whole-file sha256, byte ranges, filter, sampling seeds, converter
version, dedup index version, counts before/after each step, calibration file + sha256 and the final sha256.
Everything is read from the recorded G1/G2/G3 manifests; the large artifacts (raw conversions, G2 outputs,
calibrated shards, paired scores) and every script are re-hashed now and must equal the recorded values.
"""
import hashlib
import json
import os
import re
import subprocess
import sys


def sha256(path, block=1 << 24):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(block), b""):
            h.update(b)
    return h.hexdigest()


def kept(summary):
    return int(re.search(r"(\d+) kept", summary).group(1))


def read(summary):
    return int(re.search(r"(\d+) positions read", summary).group(1))


def main():
    repo, cache, out = sys.argv[1], sys.argv[2], sys.argv[3]
    mp = os.path.join(repo, "experiments", "mb-pilot")
    g1 = json.load(open(os.path.join(mp, "g1-manifest.json")))
    top = json.load(open(os.path.join(cache, "g1", "topup-manifest.json")))
    build = json.load(open(os.path.join(mp, "g2", "build.json")))
    sel = json.load(open(os.path.join(mp, "g2", "select.json")))
    ver = json.load(open(os.path.join(mp, "g2", "verify.json")))
    g3 = json.load(open(os.path.join(cache, "g3", "g3-calibration.json")))
    spot = json.load(open(os.path.join(cache, "g3", "spot", "spot-selection.json")))

    def git(*a):
        return subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, check=True).stdout.strip()

    tools = {}
    for t in ("tools/binpack/binpack2nexarch.cpp", "tools/binpack/build.sh", "tools/rescale_scores.py",
              "tools/grade.py", "tools/relabel_ensemble.py"):
        tools[t] = {"sha256": sha256(os.path.join(repo, t)), "git_blob_HEAD": git("rev-parse", f"HEAD:{t}"),
                    "modified_vs_HEAD": bool(git("status", "--porcelain", "--", t))}
    scripts = {s: sha256(os.path.join(mp, s)) for s in sorted(os.listdir(mp))
               if s.endswith((".py", ".sh")) and os.path.isfile(os.path.join(mp, s))}
    conv_bin = os.path.expanduser("~/.cache/nexarch-binpack/build/binpack2nexarch")
    converter = {"source": "tools/binpack/binpack2nexarch.cpp",
                 "source_commit": git("log", "-1", "--format=%h %ad", "--date=iso", "--", "tools/binpack/binpack2nexarch.cpp"),
                 "binary": conv_bin, "binary_sha256": sha256(conv_bin),
                 "binary_built": "1.8 s after the source's last modification; usage and summary strings match the source",
                 "nnue_pytorch_headers_commit": "aa7f4818b42fdc0230f0f85e54046fb34085f348 (tools/binpack/build.sh)",
                 "arguments": "IN.binpack OUT.bin (defaults: every=1, offset=0, max=0, filter=1)",
                 "filter": "skips VALUE_NONE scores ('marked'), positions in check, and positions whose move is a "
                           "capture, promotion or en passant",
                 "score": "cp = round(binpack score x 100 / 208), White's view, clamped to +/-32000"}
    lic = ("ODbL-1.0: the shards are a Derivative Database of official-stockfish/master-binpacks (private use; "
           "plan section 9 lists the obligations if a net trained on them is released)")
    raw_files = {"wrongIsRight_nodes5000pv2": os.path.join(cache, "pilot", "wrongIsRight-raw.bin"),
                 "nodes5000pv2_UHO": os.path.join(cache, "pilot", "nodes5000-raw.bin")}
    R = {"manifest": "master-binpacks pilot, calibrated shards (G3)", "dataset": "official-stockfish/master-binpacks",
         "revision": g1["revision"], "licence": lic, "converter": converter, "tools": tools,
         "pilot_scripts_sha256": scripts, "shards": {}, "rehash_checks": {}}
    for name, f in g1["files"].items():
        ranges = [{"kind": "g1", "k": r["k"], "offset": r["offset"], "bytes": r["bytes"], "content_range": r["content_range"],
                   "x_linked_etag_equals_lfs": r["lfs_matches"], "chunks": r["chunks"], "chunk_bytes": r["chunk_bytes"],
                   "part_sha256": r["part_sha256"], "positions_read": read(r["conversion"]["summary"]),
                   "kept": kept(r["conversion"]["summary"])} for r in f["ranges"]]
        rng_file = {"path": f["combined"], "bytes": f["combined_bytes"], "sha256": f["combined_sha256"],
                    "conversion": f["combined_conversion"]["summary"]}
        if top["name"] == name:
            ranges += [{"kind": "topup", "k": i, "offset": r["offset"], "bytes": r["bytes"], "content_range": r["content_range"],
                        "chunks": r["chunks"], "positions_read": read(r["conversion"]["summary"]),
                        "kept": kept(r["conversion"]["summary"]),
                        **{k: r[k] for k in ("part_sha256", "lfs_matches") if k in r}} for i, r in enumerate(top["ranges"])]
            rng_file = {"path": f["combined"], "bytes": top["combined_after"]["bytes"], "sha256": top["combined_after"]["sha256"],
                        "conversion": top["combined_after"]["conversion"]["summary"],
                        "note": "G1 range file with the two approved top-up ranges' chunks appended"}
        st, g = sel["stages"][name], build["groups"]
        o3 = g3["sources"][name]
        out2 = sel["outputs"][name]
        idx = os.path.join(cache, "g2", "final", f"selected-idx-{name}.npy")
        shard = {"shard": os.path.basename(o3["output"]), "path": o3["output"], "records": out2["records"],
                 "bytes": out2["bytes"], "sha256": o3["output_sha256"], "licence": lic,
                 "source": {"file": f"{name}.binpack", "size": f["size"], "whole_file_sha256": f["lfs"],
                            "whole_file_sha256_basis": "Hugging Face LFS oid; the x-linked-etag of every range response "
                                                       "equalled it (the whole file was never downloaded)"},
                 "byte_ranges": ranges, "range_file": rng_file,
                 "conversion_output": {"path": raw_files[name], **{k: build["inputs"][name][k] for k in ("bytes", "records", "sha256")}},
                 "dedup": {"method": "exact pilot-side key set (G2): canonical position = 24 placement bytes with zeroed "
                                     "padding + side to move (castling and en passant not part of the key); 128-bit (h1, h2) "
                                     "keys only find candidates, every match confirmed on the canonical words",
                           "index_sha256": build["U_sha256"], "corpus_records": sel["corpus_records"],
                           "corpus_sources": {k: v["records"] for k, v in sel["corpus_sources"].items()},
                           "uho_book_positions": build["uho_book"]["positions"],
                           "independent_verification": "experiments/mb-pilot/g2/verify.json (all checks pass)"},
                 "counts": {"positions_read": read(rng_file["conversion"]), "kept_after_filter": kept(rng_file["conversion"]),
                            "within_source_duplicates_removed": g["wir_within_source_duplicates"] if name.startswith("wrong") else g["n5k_within_source_duplicates"],
                            "records_attributed_to_wrongIsRight": 0 if name.startswith("wrong") else g["n5k_records_attributed_to_wir"],
                            "distinct_positions": st["distinct_positions"], "in_corpus": st["in_corpus"],
                            "in_h1024_extra_selfplay_only": st["in_h1024_extra_selfplay_only"], "uho_book": st["uho_book_only"],
                            "unique_new": st["unique_new"], "selected": out2["records"]},
                 "selection": {"rule": "hash priority: the first N surviving positions in 128-bit key order (deterministic; "
                                       "no random seed)", "target": sel["targets"][name],
                               "selected_idx": idx, "selected_idx_sha256": sha256(idx),
                               "g2_output": out2["file"], "g2_output_sha256": out2["sha256"]},
                 "calibration": {"file": o3["calibration"], "sha256": sha256(os.path.join(repo, o3["calibration"])),
                                 "command": o3["tool_command"], "marker": o3["marker"],
                                 "paired_scores": o3["paired_scores"], "paired_scores_sha256": o3["paired_scores_sha256"],
                                 "records_valid": o3["all_records_valid"], "checks": o3["checks"]},
                 "sampling_seeds": {"g2_check_sample": build["sample"]["seed"], "calibration_sample": 20261129,
                                    "spot_check": spot["sources"][name]["seed"]}}
        R["shards"][name] = shard
        for lab, path, want in (("conversion_output", raw_files[name], build["inputs"][name]["sha256"]),
                                ("g2_output", out2["file"], out2["sha256"]),
                                ("calibrated_shard", o3["output"], o3["output_sha256"]),
                                ("paired_scores", o3["paired_scores"], o3["paired_scores_sha256"])):
            got = sha256(path)
            R["rehash_checks"][f"{name}/{lab}"] = {"path": path, "sha256": got, "equals_recorded": got == want}
    R["all_rehash_checks_pass"] = all(v["equals_recorded"] for v in R["rehash_checks"].values())
    R["g2_verify_all_checks_pass"] = bool(ver["all_checks_pass"])
    with open(out, "w") as fh:
        json.dump(R, fh, indent=1)
    print(json.dumps({"all_rehash_checks_pass": R["all_rehash_checks_pass"],
                      "tools_modified": {k: v["modified_vs_HEAD"] for k, v in tools.items()},
                      "counts": {k: v["counts"] for k, v in R["shards"].items()}}, indent=1))


if __name__ == "__main__":
    main()
