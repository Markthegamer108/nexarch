"""Summarise an sf_audit.py JSONL: where the centipawn losses happen, not just the biggest ones."""
import argparse
import json
import statistics
from pathlib import Path

PHASES = ((0, 20, "opening"), (20, 60, "middlegame"), (60, 999, "endgame"))


def phase(ply):
    return next(name for lo, hi, name in PHASES if lo <= ply // 2 < hi)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jsonl", type=Path)
    ap.add_argument("--min-loss", type=int, default=150)
    args = ap.parse_args()

    games = [json.loads(line) for line in args.jsonl.open()]
    games = [g for g in games if g.get("moves") is not None]
    scored = [m for g in games for m in g["moves"] if not m["mate"]]
    print(f"{len(games)} game(s), {len(scored)} Trident moves scored")
    if not scored:
        return
    losses = [m["loss"] for m in scored]
    print(f"ACPL: mean {statistics.mean(losses):.0f}, median {statistics.median(losses):.0f}, "
          f"90th pct {sorted(losses)[int(len(losses) * 0.9)]}")
    for t in (100, 150, 200, 300, 500, 800):
        n = sum(1 for v in losses if v >= t)
        print(f"  losses >= {t:4}: {n:4}  ({100 * n / len(losses):5.1f}% of moves)")

    bad = [m for m in scored if m["loss"] >= args.min_loss]
    print(f"\n{len(bad)} move(s) >= {args.min_loss} cp by phase and by position before the move:")
    for lo, hi, name in PHASES:
        n = sum(1 for m in bad if phase(m["ply"]) == name)
        print(f"  {name:10}: {n}")
    buckets = (("winning (>+200)", lambda c: c > 200),
               ("equal (-200..+200)", lambda c: -200 <= c <= 200),
               ("worse (-600..-200)", lambda c: -600 <= c < -200),
               ("lost (<-600)", lambda c: c < -600))
    for name, test in buckets:
        n = sum(1 for m in bad if test(m["best_cp"]))
        print(f"  {name:20}: {n}")

    print("\nGames with the most blunders:")
    ranked = sorted(((sum(1 for m in g["moves"] if not m["mate"] and m["loss"] >= args.min_loss), g)
                     for g in games), key=lambda t: t[0], reverse=True)
    for n, g in ranked[:12]:
        print(f"  {n:2}  acpl {str(g.get('acpl')):>4}  {g['id']} vs {g['opponent']:14} "
              f"{g['result']:5} {g['tc']:8} {g['termination']}")

    clean = sum(1 for g in games if not any(not m["mate"] and m["loss"] >= args.min_loss
                                            for m in g["moves"]))
    print(f"\n{clean}/{len(games)} games had no move >= {args.min_loss} cp")


if __name__ == "__main__":
    main()
