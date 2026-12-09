# Gambit mode

Gambit mode lets the engine play gambits. It reads a book of gambit lines, including fan-made
ones. At every position the book covers, it weighs all the book moves against its own best move.
Positions are matched by their EPD, not by the move order, so transpositions count. The engine
decides again on every move, so it is never locked into one gambit: it can switch to another line
wherever two lines meet, and it leaves the book when no book move is good enough.

Gambit mode is on by default, with no book loaded it has no effect. The defaults balance the
engine's best move with named sacrifices: the best move always stays in the pool, a named
gambit, attack, sacrifice or trap gets a bounded selection bonus, and the search score decides
whether it is sound enough. `Gambits=false` restores exact normal play for strength tests; the
same moves, the same time use, and the same `bench` node counts.

## Sources and licensing

| Source | What it gives | License | Shipped in git? |
|---|---|---|---|
| Lichess study [Every Gambit Opening Tree](https://lichess.org/study/uOyhQM7c) by MaterialIsOverrated | 4 chapters ("All the Gambits" 835 lines, "Gambits as white" 451, "Gambits as black" 446, "READ ME"); merged, 897 distinct lines, 1,937 positions, 2,782 (position, move) pairs, up to 27 plies | not stated. **The author has not been asked for permission yet.** | **No.** Output built from it goes to `books/local/`, which is git-ignored. |
| [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) `a.tsv` … `e.tsv` | 3,865 named openings. The 1,315 whose name contains "gambit" become lines (1,284 contain "Gambit" and 31 more contain only "Countergambit"). All 446 entries named "Attack", "Counterattack" or "Countergambit" become lines too, with no material filter (Fried Liver, Marshall, Traxler and the quiet positional attacks alike). All 3,865 supply the names. | CC0 | Yes, may be shipped |
| `tools/gambit_extras.tsv` and optional `--extra-pgn` files | 13 curated sacrificial lines whose names do not contain "Gambit", including the Alien Gambit, Fried Liver, Marshall, Traxler, Lolli, Max Lange, Nakhmanson, Halloween, Cochrane, Fishing Pole, Tennison, Jerome and the Legal Trap. Duplicates with the other sources count once. | original data, MIT | Yes |

The study author's READ ME says the split into White and Black gambits is only approximate, so
the book merges all chapters and is used for both sides.

The engine contains no book data. It reads the book file at run time. `tools/build_gambit_book.py`
uses python-chess (GPL-3.0) as a separate offline tool, like the other scripts in `tools/`. The
engine stays MIT.

## Building the book

```sh
.venv/bin/python -I tools/build_gambit_book.py
```

This reads the study from `~/.cache/nexarch-gambit-sources/study/every-gambit-opening-tree.pgn`
and the openings from `~/.cache/nexarch-gambit-sources/openings/`. If either is missing, the
script downloads it from <https://lichess.org/api/study/uOyhQM7c.pgn> or from the
chess-openings GitHub repository. You can also pass the sources yourself:

```sh
.venv/bin/python -I tools/build_gambit_book.py --study path/to/study.pgn --openings path/to/chess-openings/
.venv/bin/python -I tools/build_gambit_book.py --sources lichess --out-dir books --name gambits-cc0   # CC0 + extras, can be shipped
.venv/bin/python -I tools/build_gambit_book.py --extra-pgn my-fan-gambits.pgn   # add your own
.venv/bin/python -I tools/build_gambit_book.py --exclude-names "^Queen's Gambit (Declined|Accepted)"  # drop mainstream "gambits"
```

The curated extras live in `tools/gambit_extras.tsv` (`<name><TAB><SAN moves>` per line). A PGN
passed with `--extra-pgn` is read game by game; each game is named by its `ChapterName`,
`Opening` or `Event` tag. `--extras none` leaves the curated file out; `--sources extras` builds
from the curated and extra PGN files only.

The script treats the PGN and TSV files as data: it only parses them. It will not write
study-derived output into a folder that git does not ignore, unless you pass
`--allow-tracked-output`. It writes three files to `--out-dir` (default `books/local/`):

| File | Content |
|---|---|
| `gambits.book` | One line per position: `<EPD>;<uci> <weight> [<uci> <weight> ...]`. The EPD is the first four FEN fields, with the en passant square only if an en passant capture is legal (python-chess's `Board.epd()`). Every move of both sides along every line is included. The weight is the number of distinct source lines through that (position, move). A line that appears in several chapters or sources counts once. Lines starting with `#` are comments. |
| `gambits.names` | `<EPD>;<uci>;<name>` for each book move. The name is the first available of: (1) the Lichess name of the position after the move; gambit names are preferred, then the shortest move order; (2) the study chapter's `[Opening]` tag, for the last move of the chapter's main line; (3) a short study comment that mentions a gambit; (4) the most common deepest Lichess-named position along the move's lines. |
| `gambits.epd` | Every distinct position on any line, as a FEN with the move counters of its shortest path, for self-play. Game-over positions are left out. |

Current statistics (sources downloaded 2026-12-05):

| | |
|---|---|
| distinct lines | 1,907 (897 from the study, 1,761 Lichess gambit/attack lines, 13 extras; some are in both) |
| book positions (with moves) | 3,337 |
| (position, move) pairs | 4,750; the largest weight is 1,031, for 1.e4 |
| deepest line | 36 plies |
| Lichess gambit/attack lines whose final position is not in the study | 637 of 1,761 |
| names | all 4,750 moves: 2,315 exact source names, 1 study `[Opening]` tag, 2,434 from the line |
| start positions (`gambits.epd`) | 4,608 |

## UCI options

| Option | Type | Default | Meaning |
|---|---|---|---|
| `GambitBook` | string | `<empty>` | The book file (`.../gambits.book`). Move names are read from the same path with the extension replaced by `.names`, if that file exists. `<empty>` unloads the book. |
| `Gambits` | check | `true` | Turns gambit mode on. Without a loaded book it changes nothing. |
| `GambitMargin` | spin 0–500 | 60 | How many centipawns worse than the engine's own best move a book move may be and still be considered. |
| `GambitVariety` | spin 0–100 | 60 | 0: always play the highest-valued candidate. Above 0: choose at random among the candidates, weighting each by its book weight and its value (see below). |
| `GambitAggression` | spin 0–100 | 70 | 0: pure best-move play inside the book. Above 0: add `2 × GambitAggression` centipawns (max +200) to a named gambit/attack/sacrifice/trap when choosing, and widen the margin by 3 cp per point (max +300). The bonus makes a sound sacrifice competitive with the best move without forcing out the best move. |

```text
setoption name GambitBook value books/local/gambits.book
setoption name Gambits value true
```

## How a move is chosen

1. If the position is not in the book, or none of its book moves is legal, the engine searches
   normally.
2. Otherwise the engine first runs its normal search with 60% of the move's budget (soft time,
   hard time and nodes). This gives its best move N, with score sN at depth d.
3. N is always a candidate, even when it is a book move. If N is a book move and both
   `GambitAggression` and `GambitVariety` are 0, the engine simply plays N.
4. Otherwise it runs a search restricted to the legal book moves not yet scored, up to depth d,
   with the rest of the budget. This search gets the time left of the soft budget, and never less
   than 25% of the soft budget. It always stops at the move's hard limit. A book move B, with
   score sB, is accepted if `sB >= sN − M` and the book search reached at least depth d − 2,
   where `M = GambitMargin + 3 * GambitAggression`.
5. Each candidate gets a value: its search score, plus `2 * GambitAggression` if it is a named
   gambit, attack, sacrifice or trap. The highest value is played. N keeps its real score, so a
   sacrifice must be within roughly the bonus of N to beat it; it can never be more than M worse.
   At the defaults (margin 60, aggression 70, bonus 140, M 270), a sacrifice up to about 140 cp
   worse can win, one 200 cp worse is an outside chance, and one beyond 270 cp is never played.
6. With `GambitVariety` v > 0, step 4 is repeated for the next-best book move. It stops when a
   score drops below `sN − M` or the soft budget is used up. The engine then chooses among the
   candidates with probability proportional to
   `weight^(v/100) * exp((value − best value) / (GambitMargin * v/100))`. At the default v = 60
   the temperature is 36 cp, so a 100 cp worse sacrifice with the +140 bonus is favored over the
   best move, while a quiet move 200 cp worse is rare.

Time and limits:

* The total time for the move never goes past the hard limit, or past `movetime`. When N is a
  book move, the move takes only the first 60% of the budget, and the clock keeps the rest.
* `go depth N`: both searches go to depth N, so the scores are compared at the same depth.
* `go nodes N`: the normal search gets 60% of the nodes, and the book search gets what is left.
* `go infinite`: this engine caps every search (1.5 s soft, 3 s hard), so gambit mode treats it
  like a timed search. Without that cap, the normal search would run until `stop`, and the engine
  would then play its normal best move without a book search.
* `stop` ends the current search at once. If the book search is interrupted, the engine plays the
  normal search's best move.
* With several threads, both searches use all threads. With `UCI_LimitStrength`, a book search
  result that is not a book move is ignored.

Output, for each move played from a book position:

```text
info string gambit check: normal g1f3 cp 23 d14; 3 book moves; book search f1c4 cp -5 d14; margin 270; play f1c4 (gambit) after 318 ms
info depth 14 score cp -5 nodes 486227 time 318 pv f1c4
info string gambit f1c4 Vienna Game: Stanley Variation
bestmove f1c4
```

The `info depth` summary line is printed only after a book search, so the GUI's last line shows
the move that is played. `info string gambit <uci> <name>` is printed whenever a book move is
played, including when it is also the engine's normal best move.

## Gambit self-play data

`datagen` can start games from the book positions instead of from random openings:

```sh
cd engine
./trident datagen book=../books/local/gambits.epd threads=4 seconds=3600 nodes=5000 \
    net=../nets/trident-g4.nnue out=gambit-selfplay.bin
```

* `book=FILE`: one FEN or EPD per line. The four position fields are required; move counters are
  optional. The positions are shuffled with the seed and used in turn, so every position is used
  once before any repeats. The engine plays both sides, so each start position is played from both
  sides' point of view.
* `bookplies=N`: N random plies after each book position (default 0). Use 1 or more if you play
  more games than there are positions; otherwise a repeated start replays the same game.
* `openeval` (default 400) still applies: a start is skipped if a depth-8 probe scores it above
  400 cp for either side. Raise it (for example `openeval=1000`) to keep lopsided gambits.
* Without `book=`, datagen works exactly as before.

## Limitations

* The book holds every move along each line, including the approach moves (1.e4, 2.Nf3, 3.Bc4,
  …). In about half of the book positions, the engine's own best move is already a book move. In
  those positions, gambit mode plays normally unless `GambitAggression` is raised. In a depth-10
  survey of the previous 2,608-position book, the engine's best move was a book move in 1,420,
  it played a different book move in 921, and it left the book in 267. The expanded 2,835-position
  book has not been re-surveyed.
* Gambit status comes from names. 275 Lichess "gambit" lines are mainstream Queen's Gambit
  Declined or Accepted theory. Every Lichess line named "Attack", "Counterattack" or
  "Countergambit" is included with no material filter, and the curated extras add famous
  sacrifices whose names contain none of those words. A fan-made sacrifice with no telling name
  will be missed unless it appears in the study or is added with `--extra-pgn`.
* Scores from the two searches are compared up to 2 plies apart. At fast time controls the book
  search can fall short of that depth, and then the engine plays its normal move.
  `GambitVariety` needs extra searches and is affected most.
* The book only knows each position's EPD. Move counters and repetition history are not part of
  the key.
