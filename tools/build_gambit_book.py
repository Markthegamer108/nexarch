#!/usr/bin/env python3
"""Build the plain-text gambit book for the engine's gambit mode (see docs/gambits.md).

Sources
  study    A Lichess study PGN; by default "Every Gambit Opening Tree" by MaterialIsOverrated
           (https://lichess.org/study/uOyhQM7c). Its author has not (yet) been asked for permission
           to redistribute it, so output built from it must stay out of git (default: books/local/,
           which is git-ignored). Give the PGN with --study, or let the script download it.
  lichess  lichess-org/chess-openings (CC0). Every entry whose name contains "gambit"
           (case-insensitive, so countergambits count) becomes a line; all entries supply names.
           Entries named "Attack"/"Counterattack"/"Countergambit" are added too, with no material
           filter (the Fried Liver, Marshall, Traxler, Halloween and the quiet positional attacks
           alike). Give the directory holding a.tsv .. e.tsv with --openings, or let the script
           download them.
  extras   tools/gambit_extras.tsv (original data, one "<name><TAB><SAN moves>" per line) and any
           PGN given with --extra-pgn: famous sacrificial lines whose names do not contain
           "Gambit". Use --extras none to leave them out.

Outputs (in --out-dir, default books/local/, file stem --name, default "gambits"):
  <name>.book   one line per position: "<EPD>;<uci> <weight> [<uci> <weight> ...]", where EPD is
                the first four FEN fields (en passant square only if an en passant capture is legal)
                and weight is the number of distinct source lines through that (position, move).
  <name>.names  "<EPD>;<uci>;<name>" for each book move with a known opening name.
  <name>.epd    every distinct position on any line, as a FEN with the move counters of its
                shortest path (game-over positions left out), for self-play / datagen.

The PGN and TSV files are untrusted data: they are parsed, never executed. python-chess (GPL-3.0)
is used only by this offline tool; the engine itself stays MIT.
"""
import argparse
import collections
import io
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

import chess
import chess.pgn

STUDY_URL = "https://lichess.org/api/study/uOyhQM7c.pgn"
OPENINGS_URL = "https://raw.githubusercontent.com/lichess-org/chess-openings/master/{}.tsv"
# Local copies are used when present (never commit the study copy):
CACHE = Path.home() / ".cache" / "nexarch-gambit-sources"
CACHED_STUDY = CACHE / "study" / "every-gambit-opening-tree.pgn"
CACHED_OPENINGS = CACHE / "openings"
USER_AGENT = "gambit-book-builder"
MOVE_NUMBER = re.compile(r"^\d+\.(\.\.)?$")
RESULTS = {"1-0", "0-1", "1/2-1/2", "*"}
ATTACK_NAME = re.compile(r"\b(attack|counterattack|countergambit)\b", re.IGNORECASE)


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read().decode("utf-8")


def clean_name(text):
    """Names are printed in 'info string' lines: keep them to one printable line without ';'."""
    text = "".join(ch if ch.isprintable() else " " for ch in text).replace(";", ",")
    return " ".join(text.split())[:160]


def is_gambit(name):
    return "gambit" in name.lower()


def name_rank(name, plies):
    """Preferred name first: gambit names, then the shortest move order, then alphabetical."""
    return (not is_gambit(name), plies, name)


def load_lichess(directory, stats, exclude=None):
    """Returns (gambit lines, names by EPD). Lines are (start FEN, tuple of UCI moves)."""
    lines, names = [], collections.defaultdict(list)
    entries = gambit_entries = errors = excluded = 0
    attacks = 0
    for letter in "abcde":
        text = fetch(OPENINGS_URL.format(letter)) if directory is None else \
            (Path(directory) / f"{letter}.tsv").read_text(encoding="utf-8")
        for row in text.splitlines()[1:]:
            parts = row.split("\t")
            if len(parts) < 3:
                continue
            name, movetext = clean_name(parts[1]), parts[2]
            board = chess.Board()
            try:
                for token in movetext.split():
                    if MOVE_NUMBER.match(token) or token in RESULTS:
                        continue
                    board.push(board.parse_san(token))
            except ValueError:
                errors += 1
                continue
            entries += 1
            names[board.epd()].append((name, board.ply()))
            if is_gambit(name):
                if exclude and exclude.search(name):
                    excluded += 1
                    continue
                gambit_entries += 1
                lines.append((chess.STARTING_FEN, tuple(m.uci() for m in board.move_stack)))
            elif ATTACK_NAME.search(name):
                attacks += 1
                lines.append((chess.STARTING_FEN, tuple(m.uci() for m in board.move_stack)))
    stats["lichess entries"] = entries
    stats["lichess gambit entries"] = gambit_entries
    if exclude:
        stats["lichess gambit entries left out by --exclude-names"] = excluded
    stats["lichess attack entries"] = attacks
    stats["lichess unreadable rows"] = errors
    return lines, names


def load_study(pgn_text, stats):
    """Returns (lines, per-chapter line counts, tag names, comment names).

    Tag and comment names are keyed by (EPD before the move, UCI move)."""
    lines, chapters = [], []
    tag_names, comment_names = {}, {}
    errors = 0
    stream = io.StringIO(pgn_text)
    while True:
        game = chess.pgn.read_game(stream)
        if game is None:
            break
        errors += len(game.errors)
        chapter = clean_name(game.headers.get("ChapterName") or game.headers.get("Event", "?"))
        start = game.board().fen()
        count = 0

        def walk(node, board, path):
            nonlocal count
            if not node.variations:
                if path:
                    lines.append((start, tuple(path)))
                    count += 1
                return
            for child in node.variations:
                key = (board.epd(), child.move.uci())
                if child.comment and is_gambit(child.comment) and len(child.comment.strip()) <= 80:
                    comment_names.setdefault(key, clean_name(child.comment))
                board.push(child.move)
                path.append(child.move.uci())
                walk(child, board, path)
                path.pop()
                board.pop()

        walk(game, game.board(), [])
        opening = clean_name(game.headers.get("Opening", ""))
        mainline = list(game.mainline_moves())
        if opening and opening != "?" and mainline:
            board = game.board()
            for move in mainline[:-1]:
                board.push(move)
            tag_names.setdefault((board.epd(), mainline[-1].uci()), opening)
        chapters.append((chapter, count))
    stats["study parse errors"] = errors
    return lines, chapters, tag_names, comment_names


def load_extras(paths, stats):
    """Returns (lines, names by EPD) from the tracked TSV and any extra PGN files.

    TSV rows are "<name><TAB><SAN moves>"; a PGN game is named by ChapterName, Opening or Event.
    The name is attached to the line's final position and inherited by the moves before it."""
    lines, names = [], collections.defaultdict(list)
    errors = 0

    def add(name, board):
        nonlocal errors
        if not board.move_stack:
            errors += 1
            return
        lines.append((chess.STARTING_FEN, tuple(m.uci() for m in board.move_stack)))
        names[board.epd()].append((clean_name(name) or "Extras", board.ply()))

    for path in paths:
        if not path or path == "none":
            continue
        p = Path(path)
        if not p.is_file():
            errors += 1
            print(f"  extras: cannot read {p}", file=sys.stderr)
            continue
        if p.suffix.lower() == ".pgn":
            with p.open(encoding="utf-8") as f:
                while True:
                    game = chess.pgn.read_game(f)
                    if game is None:
                        break
                    if game.errors or not game.variations:
                        errors += 1
                        continue
                    board = game.board()
                    for move in game.mainline_moves():
                        board.push(move)
                    name = (game.headers.get("ChapterName") or game.headers.get("Opening")
                            or game.headers.get("Event") or p.stem)
                    add(name, board)
            continue
        for row in p.read_text(encoding="utf-8").splitlines():
            row = row.strip()
            if not row or row.startswith("#"):
                continue
            name, sep, movetext = row.partition("\t")
            board = chess.Board()
            try:
                if not sep:
                    raise ValueError("expected <name><TAB><SAN moves>")
                for token in movetext.split():
                    if MOVE_NUMBER.match(token) or token in RESULTS:
                        continue
                    board.push(board.parse_san(token))
            except ValueError as exc:
                errors += 1
                print(f"  extras: {p.name}: cannot read {name!r}: {exc}", file=sys.stderr)
                continue
            add(name, board)
    stats["extras lines"] = len(lines)
    stats["extras unreadable entries"] = errors
    return lines, names


def check_ignored(out_dir):
    """True if git ignores files in out_dir, False if it does not, None if git cannot tell."""
    cwd = out_dir
    while not cwd.exists():
        cwd = cwd.parent
    try:
        r = subprocess.run(["git", "check-ignore", "-q", str(out_dir / "probe.book")], cwd=cwd, capture_output=True)
    except OSError:
        return None
    return {0: True, 1: False}.get(r.returncode)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--study", help=f"study PGN file (default: {CACHED_STUDY} if present, else download {STUDY_URL})")
    ap.add_argument("--openings", help="directory with lichess-org/chess-openings a.tsv .. e.tsv "
                                       f"(default: {CACHED_OPENINGS} if present, else download from GitHub)")
    ap.add_argument("--sources", choices=("all", "study", "lichess", "extras"), default="all",
                    help="which sources to build from (all = study + lichess + extras; lichess also "
                         "includes extras, so that book can be shipped)")
    ap.add_argument("--extras", metavar="TSV",
                    help="curated sacrificial lines, <name><TAB><SAN moves> (default: gambit_extras.tsv "
                         "next to this script; 'none' leaves them out)")
    ap.add_argument("--extra-pgn", action="append", default=[], metavar="PGN",
                    help="additional PGN of sacrificial lines; name each game with ChapterName, "
                         "Opening or Event (repeatable)")
    ap.add_argument("--out-dir", default="books/local")
    ap.add_argument("--name", default="gambits", help="output file stem")
    ap.add_argument("--allow-tracked-output", action="store_true",
                    help="allow study-derived output in a directory git does not ignore")
    ap.add_argument("--exclude-names", metavar="REGEX",
                    help="leave out Lichess gambit lines whose name matches (case-insensitive), "
                         "e.g. \"^Queen's Gambit (Declined|Accepted)\"; names are still used")
    args = ap.parse_args()
    if args.study is None and CACHED_STUDY.is_file():
        args.study = str(CACHED_STUDY)
    if args.openings is None and (CACHED_OPENINGS / "a.tsv").is_file():
        args.openings = str(CACHED_OPENINGS)
    if args.extras is None:
        args.extras = str(Path(__file__).with_name("gambit_extras.tsv"))

    out_dir = Path(args.out_dir)
    use_study = args.sources in ("all", "study")
    use_lichess = args.sources in ("all", "lichess")
    use_extras = args.sources in ("all", "lichess", "extras")
    if use_study and not args.allow_tracked_output and check_ignored(out_dir.resolve()) is False:
        sys.exit(f"{out_dir} is not git-ignored; the study may not be redistributed yet. "
                 "Use a git-ignored folder such as books/local/ (or --allow-tracked-output).")
    out_dir.mkdir(parents=True, exist_ok=True)

    stats = {}
    # The Lichess list is also read for the study build: its names label the study's positions.
    exclude = re.compile(args.exclude_names, re.IGNORECASE) if args.exclude_names else None
    lichess_lines, lichess_names = [], collections.defaultdict(list)
    if use_lichess or use_study:
        lichess_lines, lichess_names = load_lichess(args.openings, stats, exclude)
    if not use_lichess:
        lichess_lines = []
    study_lines, chapters, tag_names, comment_names = [], [], {}, {}
    if use_study:
        pgn = fetch(STUDY_URL) if args.study is None else Path(args.study).read_text(encoding="utf-8")
        study_lines, chapters, tag_names, comment_names = load_study(pgn, stats)
    extras_lines, extras_names = [], collections.defaultdict(list)
    if use_extras:
        extras_lines, extras_names = load_extras([args.extras, *args.extra_pgn], stats)
    for epd, entries in extras_names.items():
        lichess_names[epd].extend(entries)

    # Distinct lines (identical move sequences from several chapters or sources count once).
    sources = collections.defaultdict(set)
    for line in study_lines:
        sources[line].add("study")
    for line in lichess_lines:
        sources[line].add("lichess")
    for line in extras_lines:
        sources[line].add("extras")

    weight = collections.Counter()                 # (EPD, uci) -> distinct lines through it
    inherited = collections.defaultdict(collections.Counter)  # (EPD, uci) -> deepest names on its lines
    pair_sources = collections.defaultdict(set)
    first_ply = {}                                 # EPD -> ply of the shortest path to the position
    position_fen = {}                              # EPD -> FEN (with counters) at that shortest path
    game_over = set()
    max_plies = 0

    def visit(board):
        key = board.epd()
        if key not in first_ply or board.ply() < first_ply[key]:
            first_ply[key] = board.ply()
            position_fen[key] = board.fen()
            if board.is_game_over():
                game_over.add(key)
        return key

    for (start, moves), src in sorted(sources.items()):
        board = chess.Board(start)
        key = visit(board)
        named = None
        seen = set()
        for uci in moves:
            move = chess.Move.from_uci(uci)
            pair = (key, uci)
            board.push(move)
            key = visit(board)
            if key in lichess_names:
                named = min(lichess_names[key], key=lambda e: name_rank(*e))[0]
            if pair not in seen:
                seen.add(pair)
                weight[pair] += 1
                pair_sources[pair] |= src
                if named:
                    inherited[pair][named] += 1
        max_plies = max(max_plies, len(moves))

    # Names: exact Lichess name of the position after the move > study [Opening] tag > study
    # comment mentioning a gambit > the most common deepest named position along its lines.
    names, name_kinds = {}, collections.Counter()
    for pair in weight:
        epd, uci = pair
        board = chess.Board(epd + " 0 1")
        board.push(chess.Move.from_uci(uci))
        after = board.epd()
        if after in lichess_names:
            names[pair], kind = min(lichess_names[after], key=lambda e: name_rank(*e))[0], "exact source name"
        elif pair in tag_names:
            names[pair], kind = tag_names[pair], "study [Opening] tag"
        elif pair in comment_names:
            names[pair], kind = comment_names[pair], "study comment"
        elif inherited[pair]:
            names[pair] = max(inherited[pair].items(), key=lambda kv: (kv[1], is_gambit(kv[0]), -len(kv[0])))[0]
            kind = "inherited from the line"
        else:
            kind = "unnamed"
        name_kinds[kind] += 1

    by_position = collections.defaultdict(list)
    for (epd, uci), w in weight.items():
        by_position[epd].append((uci, w))
    order = sorted(by_position, key=lambda e: (first_ply[e], e))

    book_path = out_dir / f"{args.name}.book"
    names_path = out_dir / f"{args.name}.names"
    epd_path = out_dir / f"{args.name}.epd"
    used = {"study": "Lichess study uOyhQM7c 'Every Gambit Opening Tree' by MaterialIsOverrated "
                     "(redistribution permission pending: do not commit)",
            "lichess": "lichess-org/chess-openings gambit and sacrificial attack entries (CC0)",
            "extras": f"curated extras {Path(args.extras).name} and --extra-pgn files (original data, MIT)"}
    active = [(s, on) for s, on in (("study", use_study), ("lichess", use_lichess), ("extras", use_extras)) if on]
    header = ["# Gambit book for the engine's gambit mode, built by tools/build_gambit_book.py",
              "# Sources: " + "; ".join(used[s] for s, _ in active),
              "# Format: <EPD>;<uci> <weight> [<uci> <weight> ...]  (weight = source lines through the move)"]
    with open(book_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(header) + "\n")
        for epd in order:
            moves = sorted(by_position[epd], key=lambda mw: (-mw[1], mw[0]))
            f.write(epd + ";" + " ".join(f"{u} {w}" for u, w in moves) + "\n")
    with open(names_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("# Opening names for the book moves in %s: <EPD>;<uci>;<name>\n" % book_path.name)
        for epd in order:
            for uci, _ in sorted(by_position[epd], key=lambda mw: (-mw[1], mw[0])):
                if (epd, uci) in names:
                    f.write(f"{epd};{uci};{names[(epd, uci)]}\n")
    start_positions = [position_fen[e] for e in sorted(first_ply, key=lambda e: (first_ply[e], e)) if e not in game_over]
    with open(epd_path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(start_positions) + "\n")

    study_pairs = {p for p, s in pair_sources.items() if "study" in s}
    study_positions = {e for e, _ in study_pairs}
    lichess_finals = set()
    for start, moves in lichess_lines:
        board = chess.Board(start)
        for uci in moves:
            board.push(chess.Move.from_uci(uci))
        lichess_finals.add(board.epd())
    study_all_positions = set()
    for start, moves in study_lines:
        board = chess.Board(start)
        study_all_positions.add(board.epd())
        for uci in moves:
            board.push(chess.Move.from_uci(uci))
            study_all_positions.add(board.epd())

    print(f"sources: {args.sources} (study: {args.study or STUDY_URL if use_study else '-'}; "
          f"openings: {args.openings or 'downloaded from GitHub'}; "
          f"extras: {args.extras if use_extras else '-'}")
    for chapter, count in chapters:
        print(f"  study chapter {chapter!r}: {count} lines")
    for k, v in stats.items():
        print(f"  {k}: {v}")
    if use_study:
        print(f"  study: {len(set(study_lines))} distinct lines, {len(study_positions)} positions with moves, "
              f"{len(study_pairs)} (position, move) pairs, up to {max((len(m) for _, m in study_lines), default=0)} plies")
    if use_lichess:
        print(f"  lichess: {len(set(lichess_lines))} distinct gambit/attack lines, {len(lichess_finals)} final positions" +
              (f", {len(lichess_finals - study_all_positions)} of them not in the study" if use_study else ""))
    if use_extras:
        print(f"  extras: {len(set(extras_lines))} distinct lines, {len(extras_names)} final positions")
    print(f"book: {len(sources)} distinct lines, {len(by_position)} positions, {len(weight)} (position, move) pairs, "
          f"up to {max_plies} plies, max weight {max(weight.values(), default=0)}")
    print(f"names: {len(names)} of {len(weight)} moves named: " +
          ", ".join(f"{k} {v}" for k, v in name_kinds.most_common()))
    print(f"start positions: {len(start_positions)} distinct ({len(game_over)} game-over positions left out)")
    print(f"wrote {book_path}, {names_path}, {epd_path}")


if __name__ == "__main__":
    main()
