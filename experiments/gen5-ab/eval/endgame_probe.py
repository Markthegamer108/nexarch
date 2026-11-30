#!/usr/bin/env python3
"""Build and freeze the nodes5000 endgame test set for the Gen 5 A/B (1,000 positions, graded by SF19).

usage:
  endgame_probe.py select   REPO WORK
  endgame_probe.py exclude  REPO WORK LABEL (--files F [F ...] | --stdin --expect N | --zip ZIP --member NAME)
  endgame_probe.py sample   REPO WORK
  (grade WORK/probe.bin twice with tools/grade.py, the calibration's referee config, into probe.sf19 / probe-rerun.sf19)
  endgame_probe.py finalize REPO WORK

select   - Source: the nodes5000 audit sample (every 21st position from eight 4 MiB ranges at (2k+1)/16 of
           nodes5000pv2_UHO.binpack; none overlaps a pilot range).
         - Keeps positions that are not malformed (audit definition), are endgames (<= 10 pieces, kings
           included) and have a calibrated label above 300 cp in absolute value. The label is the pinned nodes5000
           calibration applied with the formula of tools/rescale_scores.py; the band is the G3 one.
         - Duplicates are dropped (placement + side to move, direct or colour-mirrored; first occurrence kept).
         - Writes the candidate pool.
exclude  - Streams one source against the pool with tools/audit_holdout.py (Holdout + scan / compare: the corpus
           holdout audit's key, direct and colour-mirrored) and records which pool positions it contains, plus
           the source's records and SHA-256.
sample   - Requires every exclusion source and checks it against its recorded hash and count:
           - the 30,000 calibration positions;
           - the two pilot shards;
           - the frozen A/B evaluation set;
           - the 26-file corpus. graded-g3, self-play 11-22, the 20 Lichess shards and the fishnet ZIP member are
             checked against holdout-audit.json. The three T80 files are regenerated from the local binpacks as
             in G2 and checked against G2's stream hashes; positions equal the Kaggle files, which differ only
             in rescaled scores.
         - Draws 1,000 eligible positions uniformly (seed 20261201).
finalize - Requires both SF19 runs to cover all 1,000 positions with identical scores.
         - Writes probe.csv / probe.npz (FEN as fed to SF19, raw and calibrated labels, SF19 score, mate flag),
           descriptive label-vs-SF19 statistics and the manifest.
         - Makes every frozen file read-only.
"""
import datetime
import hashlib
import json
import os
import sys
import time
import zipfile
from pathlib import Path

import numpy as np

SOURCE = Path.home() / ".cache/nexarch-mb-audit/work/mb-nodes5000pv2_UHO.bin"
SOURCE_SHA = "3bfab560ef15aa01ef6cf1bce4976dbd04bce08df4096e2bbba05037174e441a"
TABLE = "experiments/mb-calibration/calibration-nodes5000pv2_UHO.json"
TABLE_SHA = "9b8707e7413be20a286a098496cc340f81ab4e8682518c7b95415691918e98af"
EVAL = "experiments/gen5-ab/eval/eval-g5-ab.bin"
EVAL_SHA = "b8441f464f1ee88f6e1b9366d7f5083a949bda56bbb1b5bdbf9966466e43ff88"
PILOT = {"pilot-wrongIsRight-60M.calibrated.bin": "6533e38d5b32146369fa6bacecd12751b3381851512add3dab4ec6621bf69481",
         "pilot-nodes5000-40M.calibrated.bin": "ff657cd54678c1c55558562d702bdcbbfc5324ab75d7a11f2aa180193e1d030a"}
T80 = {"t80-jan": "t80-2024-01-jan.bin", "t80-feb": "t80-2024-02-feb.bin", "t80-mar": "t80-2024-03-mar.bin"}
CORPUS_LABELS = ["t80-jan", "t80-feb", "t80-mar", "graded-g3", "selfplay-1122", "lichess", "fishnet"]
LABELS = ["calibration", "pilot"] + CORPUS_LABELS + ["eval"]
MAX_PIECES, BAND, N, SEED = 10, 300, 1000, 20261201
CORPUS_POSITIONS = 2_042_685_943
CHUNK = 262_144


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def tools(repo):
    sys.path.insert(0, str(Path(repo) / "tools"))
    import audit_holdout as ah
    return ah


def calibrated_stm(rec, repo):
    """Calibrated label from the side to move, exactly as tools/rescale_scores.py computes it."""
    if sha256(Path(repo) / TABLE) != TABLE_SHA:
        raise SystemExit(f"{TABLE} is not the pinned calibration")
    tab = json.load(open(Path(repo) / TABLE))
    xp, fp = np.array(tab["x_cp_stm"], np.float64), np.array(tab["p_stm"], np.float64)
    sign = np.where(rec["stm"] == 0, 1.0, -1.0)
    p = np.clip(np.interp(rec["score"].astype(np.float64) * sign, xp, fp), 0.001, 0.999)
    white = np.round(400 * np.log(p / (1 - p)) * sign).astype(np.int16)
    return white.astype(np.int64) * sign.astype(np.int64)


def cmd_select(repo, work):
    ah = tools(repo)
    data = SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA:
        raise SystemExit(f"{SOURCE} is not the recorded audit sample")
    rec, words = ah.read_records(data)
    cal = calibrated_stm(rec, repo)
    pieces = np.bitwise_count(np.ascontiguousarray(rec["occ"]))
    bad = ah.malformed(rec, words)
    counts = {"source": int(len(rec)), "malformed": int(bad.sum())}
    keep = ~bad & (pieces <= MAX_PIECES)
    counts["endgame_le10"] = int(keep.sum())
    keep &= np.abs(cal) > BAND
    counts["calibrated_abs_gt300"] = int(keep.sum())
    cand = np.flatnonzero(keep)
    w, s = np.ascontiguousarray(words[cand]), rec["stm"][cand]
    wm = ah.reflected(w)
    canon = np.minimum(ah.fingerprint(w, s), ah.fingerprint(wm, 1 - s))
    _, first, inverse = np.unique(canon, return_index=True, return_inverse=True)
    kd, km = ah.packed_keys(w, s), ah.packed_keys(wm, 1 - s)
    rep = first[inverse.reshape(-1)]
    if not ((kd == kd[rep]).all(1) | (kd == km[rep]).all(1)).all():
        raise SystemExit("fingerprint collision among the candidates")
    pool = cand[np.sort(first)]
    counts["distinct"] = int(len(pool))
    work.mkdir(parents=True, exist_ok=True)
    (work / "pool.bin").write_bytes(rec[pool].tobytes())
    np.save(work / "pool-index.npy", pool)
    info = {"source": {"path": str(SOURCE), "sha256": SOURCE_SHA, "records": int(len(rec))},
            "calibration_table": {"path": TABLE, "sha256": TABLE_SHA},
            "filters": {"malformed": "tools/audit_holdout.malformed", "endgame": f"pieces <= {MAX_PIECES} (kings included)",
                        "band": f"|calibrated label, side to move| > {BAND} cp",
                        "distinct": "placement + side to move, direct or colour-mirrored; first occurrence kept"},
            "counts": counts, "pool_sha256": sha256(work / "pool.bin")}
    json.dump(info, open(work / "pool.json", "w"), indent=1)
    print(json.dumps(counts))


def stream(chunks, holdout, ah):
    h, rows, bad, matches, buf = hashlib.sha256(), 0, 0, 0, b""
    for data in chunks:
        h.update(data)
        buf += data
        cut = len(buf) - len(buf) % 32
        if not cut:
            continue
        records, words = ah.read_records(buf[:cut])
        buf = buf[cut:]
        rows += len(records)
        bad += int(ah.malformed(records, words).sum())
        hit, n = holdout.compare(records, words)
        matches += n
        holdout.seen[hit] = True
    if buf:
        raise SystemExit(f"stream ended inside a record ({len(buf)} bytes left)")
    return {"positions": rows, "bytes": rows * 32, "sha256": h.hexdigest(), "malformed": bad,
            "overlapping_training_rows": matches}


def cmd_exclude(repo, work, label, argv):
    ah = tools(repo)
    holdout = ah.Holdout((work / "pool.bin").read_bytes())
    t = time.time()
    sources = []
    if argv[0] == "--files":
        for f in argv[1:]:
            sources.append({"path": str(Path(f).resolve()), **ah.scan(Path(f), holdout, CHUNK)})
    elif argv[0] == "--stdin":
        expect = int(argv[argv.index("--expect") + 1])
        r = stream(iter(lambda: sys.stdin.buffer.read(CHUNK * 32), b""), holdout, ah)
        if r["positions"] != expect:
            raise SystemExit(f"{label}: {r['positions']:,} positions streamed, {expect:,} expected")
        sources.append({"path": "stdin", **r})
    elif argv[0] == "--zip":
        zpath, member = argv[1], argv[argv.index("--member") + 1]
        with zipfile.ZipFile(zpath) as z, z.open(member) as f:  # zipfile checks the member's CRC-32 at the end
            r = stream(iter(lambda: f.read(CHUNK * 32), b""), holdout, ah)
        sources.append({"path": f"{Path(zpath).resolve()}!{member}", **r})
    else:
        raise SystemExit("exclude needs --files, --stdin or --zip")
    (work / "hits").mkdir(exist_ok=True)
    np.save(work / "hits" / f"{label}.npy", holdout.seen)
    info = {"label": label, "sources": sources, "positions": sum(s["positions"] for s in sources),
            "pool_positions_hit": int(holdout.seen.sum()), "seconds": round(time.time() - t, 1)}
    json.dump(info, open(work / "hits" / f"{label}.json", "w"), indent=1)
    print(f"{label}: {info['positions']:,} positions, {info['pool_positions_hit']:,} pool positions hit, {info['seconds']}s")


def cmd_sample(repo, work):
    repo = Path(repo)
    pool = json.load(open(work / "pool.json"))
    n_pool = pool["counts"]["distinct"]
    hits, info = {}, {}
    for label in LABELS:
        info[label] = json.load(open(work / "hits" / f"{label}.json"))
        hits[label] = np.load(work / "hits" / f"{label}.npy")
        assert len(hits[label]) == n_pool
    by_name = lambda label: {Path(s["path"].split("!")[-1]).name: s for s in info[label]["sources"]}
    problems = []
    sel = json.load(open(repo / "experiments/mb-calibration/selection.json"))["files"]
    want = {Path(v["output"]).name: v["output_sha256"] for v in sel.values()}
    if {k: v["sha256"] for k, v in by_name("calibration").items()} != want:
        problems.append("calibration files differ from experiments/mb-calibration/selection.json")
    if {k: v["sha256"] for k, v in by_name("pilot").items()} != PILOT:
        problems.append("pilot shards differ from the G4 pins")
    if [s["sha256"] for s in info["eval"]["sources"]] != [EVAL_SHA]:
        problems.append("the evaluation set differs from the frozen eval-g5-ab.bin")
    audit = {Path(f["path"]).name: f for f in json.load(open(repo / "data/eval/holdout-audit.json"))["files"]}
    for label in ("graded-g3", "selfplay-1122", "lichess", "fishnet"):
        for name, s in by_name(label).items():
            if (s["sha256"], s["positions"]) != (audit[name]["sha256"], audit[name]["positions"]):
                problems.append(f"{label} {name} differs from holdout-audit.json")
    for label, name in T80.items():
        s = info[label]["sources"][0]
        g2 = json.load(open(repo / f"experiments/mb-pilot/g2/corpus/{label}.json"))["members"][0]
        if (s["positions"], s["sha256"]) != (audit[name]["positions"], g2["sha256"]):
            problems.append(f"{label}: regenerated stream differs from the G2 regeneration or the corpus count")
    corpus_total = sum(info[label]["positions"] for label in CORPUS_LABELS)
    if corpus_total != CORPUS_POSITIONS:
        problems.append(f"corpus streamed {corpus_total:,} positions, expected {CORPUS_POSITIONS:,}")
    if problems:
        raise SystemExit("\n".join(problems))
    left, steps = np.ones(n_pool, bool), {}
    for group, labels in (("calibration", ["calibration"]), ("pilot", ["pilot"]), ("corpus", CORPUS_LABELS), ("eval", ["eval"])):
        for label in labels:
            left &= ~hits[label]
        steps[f"after_{group}"] = int(left.sum())
    eligible = np.flatnonzero(left)
    if len(eligible) < N:
        raise SystemExit(f"only {len(eligible)} eligible positions for a sample of {N}")
    pick = np.sort(np.random.default_rng(SEED).choice(eligible, N, replace=False))
    pool_rec = np.fromfile(work / "pool.bin", dtype=np.dtype((np.void, 32)))
    pool_index = np.load(work / "pool-index.npy")
    pool_rec[pick].tofile(work / "probe.bin")
    np.save(work / "probe-index.npy", pool_index[pick])
    selection = {"pool": pool, "exclusions": {label: {"pool_positions_hit": int(hits[label].sum()), "positions": info[label]["positions"],
                                                      "sources": info[label]["sources"], "seconds": info[label]["seconds"]}
                                              for label in LABELS},
                 "remaining": steps, "corpus_positions_streamed": corpus_total,
                 "sample": {"size": N, "seed": SEED, "method": "numpy default_rng(seed).choice(eligible, size, replace=False), "
                                                               "then source order", "eligible": int(len(eligible))},
                 "probe_sha256": sha256(work / "probe.bin"), "probe_index_sha256": sha256(work / "probe-index.npy")}
    json.dump(selection, open(work / "selection.json", "w"), indent=1)
    print(json.dumps({"pool": n_pool, "hits": {k: int(v.sum()) for k, v in hits.items()}, "remaining": steps,
                      "eligible": int(len(eligible)), "probe_sha256": selection["probe_sha256"]}))


def stats(label, sf):
    nm = np.abs(sf) < 30000
    x, y = label[nm].astype(np.float64), sf[nm].astype(np.float64)
    d = y - x
    return {"n": int(nm.sum()), "sf19_mates": int((~nm).sum()), "mae": round(float(np.abs(d).mean()), 2),
            "median_abs": float(np.median(np.abs(d))), "bias_sf19_minus_label": round(float(d.mean()), 2),
            "pearson": round(float(np.corrcoef(x, y)[0, 1]), 4), "ols_slope_sf19_on_label": round(float(np.polyfit(x, y, 1)[0]), 4),
            "share_abs_diff_gt100": round(float((np.abs(d) > 100).mean()), 4),
            "share_abs_diff_gt300": round(float((np.abs(d) > 300).mean()), 4),
            "sign_agreement": round(float((np.sign(label) == np.sign(sf)).mean()), 4)}


def cmd_finalize(repo, work):
    import chess
    ah = tools(repo)
    from relabel_ensemble import MATE_RAW, to_fen
    if (work / "manifest.json").exists():
        raise SystemExit("already frozen: refusing to overwrite")
    rec = np.fromfile(work / "probe.bin", dtype=ah.RECORD)
    src_index = np.load(work / "probe-index.npy")
    runs = {}
    for name in ("probe", "probe-rerun"):
        meta = np.load(work / f"{name}.sf19.meta.npz")
        runs[name] = {meta["key"][i].tobytes(): int(meta["raw"][i, 0]) for i in range(len(meta["key"]))}
    keys = [r.tobytes() for r in rec]
    if any(set(r) != set(keys) for r in runs.values()) or len(set(keys)) != N:
        raise SystemExit("the SF19 runs do not cover the 1,000 probe positions exactly")
    if any(runs["probe"][k] != runs["probe-rerun"][k] for k in keys):
        raise SystemExit("the two SF19 runs disagree")
    sf = np.array([runs["probe"][k] for k in keys], np.int64)
    if (sf == -32768).any():
        raise SystemExit("SF19 returned no score for some positions")
    sign = np.where(rec["stm"] == 0, 1, -1).astype(np.int64)
    raw_stm = rec["score"].astype(np.int64) * sign
    cal_stm = calibrated_stm(rec, repo)
    pieces = np.bitwise_count(np.ascontiguousarray(rec["occ"])).astype(np.int64)
    fens = [to_fen(r) for r in rec]
    valid = [chess.Board(f).is_valid() for f in fens]
    mate = np.abs(sf) >= MATE_RAW
    result = {0: "0-1", 1: "1/2-1/2", 2: "1-0"}
    with open(work / "probe.csv", "w") as f:
        f.write("probe_id,source_index,fen,fen_valid,pieces,side_to_move,fullmove,halfmove,result_white,raw_label_white,"
                "raw_label_stm,calibrated_label_stm,sf19_stm,sf19_mate,sf19_white\n")
        for i in range(N):
            f.write(f"{i},{int(src_index[i])},{fens[i]},{int(valid[i])},{pieces[i]},{'b' if rec['stm'][i] else 'w'},"
                    f"{int(rec['fullmove'][i])},{int(rec['halfmove'][i])},{result[int(rec['result'][i])]},{int(rec['score'][i])},"
                    f"{raw_stm[i]},{cal_stm[i]},{sf[i]},{int(mate[i])},{sf[i] * sign[i]}\n")
    np.savez(work / "probe.npz", source_index=src_index, fen=np.array(fens), pieces=pieces, raw_label_stm=raw_stm,
             calibrated_label_stm=cal_stm, sf19_stm=sf, sf19_mate=mate, record=rec)
    sel = json.load(open(work / "selection.json"))
    frozen = ["probe.bin", "probe-index.npy", "selection.json", "probe.csv", "probe.npz", "pool.json"] + \
             [f"{n}.sf19{s}" for n in ("probe", "probe-rerun") for s in ("", ".meta.npz", ".roles.json")] + \
             ["grade-probe.log", "grade-probe-rerun.log"]
    manifest = {
        "name": "gen5-ab-nodes5000-endgame-probe",
        "purpose": "frozen test set for the A/B: nodes5000 endgames (<= 10 pieces) with |calibrated label| > 300 cp, "
                   "unseen by both arms, graded by SF19 at 20k nodes",
        "created_utc": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat(),
        "created_by": {"script": "experiments/gen5-ab/eval/endgame_probe.py", "sha256": sha256(__file__)},
        "source": sel["pool"]["source"], "calibration_table": sel["pool"]["calibration_table"],
        "filters": sel["pool"]["filters"], "counts": {**sel["pool"]["counts"], **sel["remaining"],
                                                      "eligible": sel["sample"]["eligible"], "sampled": N},
        "exclusion_hits": {k: v["pool_positions_hit"] for k, v in sel["exclusions"].items()},
        "sample": sel["sample"],
        "grading": {"tool": "tools/grade.py", "config": "experiments/mb-calibration/referee-sf19.json",
                    "config_sha256": sha256(Path(repo) / "experiments/mb-calibration/referee-sf19.json"),
                    "engine": "engines/bin/stockfish", "engine_sha256": sha256(Path(repo) / "engines/bin/stockfish"),
                    "command": "tools/grade.py --config experiments/mb-calibration/referee-sf19.json --data probe.bin "
                               "--out probe.sf19 --nodes 20000 --workers 6 --seconds 3600 (and again into probe-rerun.sf19)",
                    "runs_identical": True, "positions_graded": N, "sf19_mates": int(mate.sum())},
        "fen": {"from": "tools/relabel_ensemble.to_fen (the grader's own; castling inferred, no en passant)",
                "valid": int(sum(valid))},
        "composition": {"pieces": {str(k): int(v) for k, v in zip(*np.unique(pieces, return_counts=True))},
                        "calibrated_positive": int((cal_stm > 0).sum()), "calibrated_negative": int((cal_stm < 0).sum()),
                        "sf19_abs_gt300": int((np.abs(sf) > 300).sum())},
        "labels_vs_sf19": {"calibrated": stats(cal_stm, sf), "raw": stats(raw_stm, sf)},
        "files": {name: sha256(work / name) for name in frozen},
    }
    json.dump(manifest, open(work / "manifest.json", "x"), indent=1)
    for name in frozen + ["manifest.json"]:
        os.chmod(work / name, 0o444)
    print(json.dumps({k: manifest[k] for k in ("counts", "exclusion_hits", "composition", "labels_vs_sf19")}, indent=1))


def main():
    cmd, repo, work = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
    if cmd == "select":
        cmd_select(repo, work)
    elif cmd == "exclude":
        cmd_exclude(repo, work, sys.argv[4], sys.argv[5:])
    elif cmd == "sample":
        cmd_sample(repo, work)
    elif cmd == "finalize":
        cmd_finalize(repo, work)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
