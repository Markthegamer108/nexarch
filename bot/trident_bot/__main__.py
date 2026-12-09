"""python -m trident_bot [run | check | lines | upgrade]"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import types

from .bot import TridentBot, resolve_engine
from .config import ENV_FILE, Config
from .lichess import Lichess
from .lines import LINES
from .talk import Nemotron, RateLimiter, TalkState, Talker


def cmd_run(_args) -> int:
    bot = TridentBot(Config.load())

    def stop(signum, _frame):
        logging.getLogger("trident").info("stopping (signal %s)", signum)
        bot.request_stop()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    return bot.run()


def cmd_check(args) -> int:
    import chess.engine

    cfg = Config.load()
    ok = True
    print(f"settings:  {ENV_FILE} ({'found' if ENV_FILE.exists() else 'missing'})")
    print(f"lichess:   token {'set' if cfg.lichess_token else 'MISSING'}")
    if cfg.lichess_token:
        try:
            account = Lichess(cfg.lichess_token, cfg.api_base).account()
            title = account.get("title") or "none"
            print(f"account:   {account.get('username')} (title {title})" + ("" if title == "BOT" else "  <- NOT a BOT"))
            ok = ok and title == "BOT"
        except Exception as e:
            print(f"account:   unavailable: {e}")
            ok = False
    engine = resolve_engine(cfg.engine)
    try:
        eng = chess.engine.SimpleEngine.popen_uci(str(engine), cwd=str(engine.parent), timeout=20)
        print(f"engine:    {engine} -> {eng.id.get('name')}")
        eng.quit()
    except Exception as e:
        print(f"engine:    {engine} FAILED: {e}")
        ok = False
    print(f"AI:        {'key set' if cfg.nvidia_api_key else 'no key (ready-made replies only)'}, "
          f"{cfg.nvidia_model}, at most {cfg.llm_rpm}/min")
    if args.ai and cfg.nvidia_api_key:
        cfg.ai_chat = True
        llm = Nemotron(cfg.nvidia_api_key, cfg.nvidia_model, RateLimiter(5, 5))
        talker = Talker(cfg, types.SimpleNamespace(chat=lambda *a: True), llm)
        game = types.SimpleNamespace(game_id="test", opponent="tester", talk=TalkState(),
                                     state_text=lambda: "you are white, move 12, you are up 3 points of material, their move")
        print(f"AI reply:  {talker.answer(game, ['is that all you have?'])}")
        talker.close()
    return 0 if ok else 1


def cmd_lines(_args) -> int:
    """One example line from every category."""
    talker = Talker(Config(talk=True), types.SimpleNamespace(chat=lambda *a: True))
    game = types.SimpleNamespace(game_id="x", opponent="Magnus", talk=TalkState())
    sample = {"move": "Nxe5", "their": "Bg4", "piece": "knight", "promo": "queen", "mate": 3}
    for category in LINES:
        print(f"{category:15} {talker.pick(game, category, sample)}")
    talker.close()
    return 0


def cmd_upgrade(_args) -> int:
    """Turn the token's account into a BOT account (Lichess allows this only with zero games played)."""
    cfg = Config.load()
    api = Lichess(cfg.lichess_token, cfg.api_base)
    account = api.account()
    name, title = account.get("username"), account.get("title")
    if title == "BOT":
        print(f"{name} is already a BOT account.")
        return 0
    games = int((account.get("count") or {}).get("all") or 0)
    if games:
        print(f"{name} has played {games} games: Lichess only upgrades accounts with none.")
        return 1
    print(f"This turns {name} into a BOT account. It can NEVER be a normal account again.")
    try:
        typed = input(f"Type the username ({name}) to upgrade it: ").strip()
    except (EOFError, KeyboardInterrupt):
        typed = ""
    if typed != name:
        print("Not upgraded.")
        return 1
    api.upgrade_to_bot()
    print(f"{name} is now: {api.account().get('title')}")
    return 0


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s", datefmt="%H:%M:%S")
    for noisy in ("urllib3", "chess.engine", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(prog="python -m trident_bot", description="Trident, a Lichess bot")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("run", help="play on Lichess (the default)")
    check = sub.add_parser("check", help="check the token, account, engine and AI key")
    check.add_argument("--ai", action="store_true", help="also make one test AI reply (1 request)")
    sub.add_parser("lines", help="print an example line from every category")
    sub.add_parser("upgrade", help="upgrade the token's account to a BOT account (irreversible)")
    args = parser.parse_args(argv)
    command = {"run": cmd_run, "check": cmd_check, "lines": cmd_lines, "upgrade": cmd_upgrade}[args.cmd or "run"]
    return command(args)


if __name__ == "__main__":
    sys.exit(main())
