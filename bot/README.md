# Trident: a Lichess bot

**Motto: “Spear the fish.” Blub.**

Plays as **Trident-bot** on Lichess with the Trident engine (`~/Trident/trident`, so your latest engine
build and network are always the ones used), and talks in the game chat like an ancient, cosmic presence
wearing the mask of a polite chess opponent: formal, faintly ominous, certain of the ending.

## How it talks

* **After each of its moves**, it posts a line picked for the situation: the opening, a capture, a check,
  castling, a promotion, your blunder or your good move (from the engine's evaluation), a forced mate it
  found (or one you have), winning, losing, the endgame, a low clock. The lines live in
  `trident_bot/lines_bank.json` — 20,000 recorded lines across 40 situations — with the older
  hand-written set in `trident_bot/lines.py` kept only as a fallback when the bank is missing. They
  **use no AI requests**. Ordinary lines stay at least 2 s apart, so bullet
  skips a few; important ones always go out.
* **While you think** (3+ minute games) it nudges you at about 25 s, 70 s and 170 s.
* **When you chat**, it answers **instantly** from a recorded bank of thousands of lines that the AI
  wrote ahead of time (`trident_bot/lines_bank.json`).
  "gl", "gg", "hi" and "thanks" have their own ready lines. Nothing is generated during the game, so a
  reply never waits on the network; set `TRIDENT_AI_CHAT=1` if you want the AI to answer unusual
  messages live again (the bank stays the fallback). A burst of messages gets one answer.
* Draw offers and takebacks are declined with a line.
* **Every message is checked against Lichess's own list of flagged chat words** (copied from Lichess's
  source in `trident_bot/lichess_words.py`), so the bot never says the words Lichess mutes or reports
  accounts for. Harmless-looking examples: run, scared, cry, weak, beach, blow, price, engine.

## Commands

```bash
cd ~/projects/trident-bot
.venv/bin/python -m trident_bot check --ai   # token, account, engine, one test AI reply
.venv/bin/python -m trident_bot lines        # an example line from every situation
.venv/bin/python -m unittest discover -s tests   # tests (no account or network needed)

systemctl --user start trident-bot           # run it on this PC
systemctl --user stop trident-bot            # stop (a game in progress continues after the next start)
systemctl --user restart trident-bot         # safe mid-game: it reconnects and plays on
systemctl --user enable trident-bot          # also start it at login
journalctl --user -u trident-bot -f          # watch games and chat live
```

Settings live in `.env` (mode 600, never committed); every option is listed in `.env.example`.

## What it plays

Every game with standard chess rules, rated or casual, against humans and bots:

* **Every speed**: UltraBullet (1/4+0) and 0+1 up to 180-minute classical, **up to 5 live games at
  once** (`TRIDENT_MAX_GAMES`, with a floor of `TRIDENT_MIN_GAMES` bot games when nobody is waiting).
  `TRIDENT_BOT_GAMES_MAX` caps bot-vs-bot games separately (humans still fill every slot, and the
  floor overrides the cap), so a small server keeps its searches deep instead of splitting the CPU
  five ways.
  A challenge that arrives with no free slot is declined "later", **queued**, and Trident challenges
  that player back (same clock, colour and variant) when a slot frees, holding the challenge open for
  up to 2 minutes. The owner is always first in the queue, then humans, then bots. Humans keep a
  reserved slot once the floor is reached, so a waiting person never loses their turn to a bot.
  The queue survives restarts and forgets entries older than an hour. Think time comes from the
  server clock (about 1/45 of the remaining clock plus most of the increment, capped by
  `TRIDENT_MAX_MOVE_TIME=15`), so long games get deeper searches and bullet stays fast.
* **Random bot challenges**: when idle and the queue is empty, every 15 minutes it challenges a random
  online bot (casual, standard, a random clock from `TRIDENT_BOT_CHALLENGE_TIMES`) and holds that
  challenge for 30 s. With `TRIDENT_BOT_CHALLENGE_MIN_RATING=3000` it only picks bots rated at least
  3000 in that time control (bullet/blitz/rapid), so the games are against the top tier. The moment a
  game ends it refills that slot immediately; a declined challenge is retried after
  `TRIDENT_BOT_CHALLENGE_RETRY` seconds. With `TRIDENT_ACCEPT_HUMANS=0` (training mode) every human
  challenge is declined. Bots that decline or don't answer are skipped for 6 hours. The interval is
  `TRIDENT_BOT_CHALLENGE_INTERVAL=900` seconds in `.env`.
* **Correspondence and unlimited**, up to 10 at once, alongside a live game. It thinks 10 s per move,
  stays connected 2.5 minutes after moving, then disconnects and checks back every 5 minutes for games
  where it's its turn. The engine only runs while it thinks. Stopping the bot never resigns these.
* **From Position**: any legal starting position.
* **Chess960**: the engine runs in Chess960 mode for these games, so it castles from the rooks'
   actual files (the king-to-rook UCI encoding) and every move it makes stays legal. python-chess
   syncs the engine's `UCI_Chess960` option automatically before every search (based on the board's
   960 flag); the bot never sets it by hand, since that option is auto-managed.

The other Lichess variants (Crazyhouse, Atomic, Antichess, King of the Hill, Three-check, Horde,
Racing Kings) change the rules themselves - drops, explosions, forced captures, no king, other ways to
win - which the Trident engine doesn't know, so it declines them ("not this variant").

## Game log

Every finished game is saved for later analysis:

* `games/trident-games.pgn` - the full games, appended in the order they finished;
* `games/index.jsonl` - one JSON line per game: id, date, time, event, players, ratings, result,
  termination, time control, variant, ECO/opening, and number of plies.

The bot logs a game when Lichess reports it finished, and **on startup it also fetches any games
played while it was offline**, so the log catches up across restarts. `games/` is git-ignored; it
contains only public game records.

## Moving it to Oracle Cloud (OCI) later

* Use an **Ubuntu 24.04** image. The Trident binaries need glibc 2.38 and libstdc++ from GCC 13+, which
  older images (Oracle Linux 9, Ubuntu 22.04, Debian 12) don't have.
* **AMD "VM.Standard.E2.1.Micro"** (x86, always free): `trident` runs as-is (the CPU has AVX2; on one
  without it, `trident-compat` is picked automatically). Only 1/8 of a core, so it plays faster and weaker.
* **Ampere A1** (ARM, always free, up to 4 cores and 24 GB): the x86 binaries won't run there. Build
  Trident on the VM from `~/projects/trident/engine` (`make ARCH=native`; the AVX2 code in `nnue.cpp` has a
  portable fallback) and set `TRIDENT_ENGINE` to it.
* Copy this folder plus `~/Trident` (the engine, its `.nnue` and book), create the venv
  (`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`), copy `.env`, and install
  `deploy/trident-bot.service` (as a user service with `loginctl enable-linger`, or as a system service).
  **Stop it here first**: Lichess allows one event stream per token, so two copies would fight.
