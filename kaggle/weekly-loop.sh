#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Master launcher for the weekly Gen 5 loop.
# Run this every Saturday: it trains, launches self-play fleet, tracks Elo.
#
# Usage: bash kaggle/weekly-loop.sh [train|fleet|retrain|track|lines|all]
#   train   - GPU training (h1024 full data)
#   fleet   - CPU self-play fleet (20 workers)
#   retrain - Weekly retrain on all data
#   track   - Track Elo from latest panel
#   lines   - top up the bot's recorded chat line bank with the AI (offline)
#   all     - Run train -> fleet -> track -> lines (default)

set -euo pipefail
cd "$(dirname "$0")/.."

MODE=${1:-all}
WEEK=$(date -u +%Y-W%V)

say() { printf '%s\n' "$*"; }

case "$MODE" in
    train)
        say "=== SATURDAY GPU TRAIN: h1024 full data ==="
        bash kaggle/launch-train-g5-h1024.sh
        ;;
    fleet)
        say "=== CPU SELF-PLAY FLEET ==="
        bash kaggle/selfplay-fleet.sh
        ;;
    retrain)
        say "=== WEEKLY RETRAIN ON ALL DATA ==="
        bash kaggle/retrain-weekly.sh
        ;;
    track)
        say "=== ELO TRACKING ==="
        LATEST_PANEL=$(ls -t kaggle-out/*/panel/results.json 2>/dev/null | head -1)
        if [ -n "$LATEST_PANEL" ]; then
            .venv/bin/python tools/track_elo.py "$LATEST_PANEL" --label "$WEEK"
        else
            say "No panel results found"
        fi
        ;;
    lines)
        say "=== CHAT LINE BANK TOP-UP ==="
        # The bot answers chat from recorded lines; the AI only writes new ones here, offline.
        PY_BOT=python3
        [ -x /home/mark/projects/trident-bot/.venv/bin/python ] && PY_BOT=/home/mark/projects/trident-bot/.venv/bin/python
        ( cd bot && "$PY_BOT" tools/gen_lines.py --workers 2 ) \
            || say "line bank not topped up (needs NVIDIA_API_KEY, e.g. the bot's .env on the server)"
        ;;
    all)
        say "=== FULL WEEKLY LOOP: $WEEK ==="
        say "Step 1/3: GPU Training"
        bash kaggle/launch-train-g5-h1024.sh
        
        say "Step 2/3: CPU Self-Play Fleet"
        bash kaggle/selfplay-fleet.sh
        
        say "Step 3/4: Elo Tracking"
        LATEST_PANEL=$(ls -t kaggle-out/*/panel/results.json 2>/dev/null | head -1)
        if [ -n "$LATEST_PANEL" ]; then
            .venv/bin/python tools/track_elo.py "$LATEST_PANEL" --label "$WEEK"
        fi
        say "Step 4/4: Chat line bank"
        PY_BOT=python3
        [ -x /home/mark/projects/trident-bot/.venv/bin/python ] && PY_BOT=/home/mark/projects/trident-bot/.venv/bin/python
        ( cd bot && "$PY_BOT" tools/gen_lines.py --workers 2 ) \
            || say "line bank not topped up (needs NVIDIA_API_KEY, e.g. the bot's .env on the server)"
        say "Weekly loop complete. Next: wait for panel, then retrain next Saturday."
        ;;
    *)
        echo "Usage: $0 [train|fleet|retrain|track|lines|all]"
        exit 1
        ;;
esac