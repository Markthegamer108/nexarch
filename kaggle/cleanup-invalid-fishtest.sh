#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Remove the 200 Fishtest datasets that contain only a Cloudflare HTML page.
# Dry run by default. Set APPLY=1 to actually delete.
# See docs/data-audit-fishtest.md.

set -euo pipefail
cd "$(dirname "$0")/.."

LIST=${1:-data/acquired/master/invalid_fishtest_datasets.txt}
APPLY=${APPLY:-0}
[ -f "$LIST" ] || { echo "list not found: $LIST"; exit 1; }

count=0
while IFS= read -r slug; do
    [ -n "$slug" ] || continue
    case "$slug" in
        nexarch-fishtest-*) ;;
        *) echo "refusing unexpected slug: $slug"; exit 1 ;;
    esac
    count=$((count + 1))
    if [ "$APPLY" = 1 ]; then
        .venv/bin/kaggle datasets delete "markthegamer108/$slug" --yes 2>&1 | tail -1
    else
        echo "would delete markthegamer108/$slug"
    fi
done < "$LIST"

if [ "$APPLY" = 1 ]; then
    echo "deleted $count datasets"
else
    echo "dry run: $count datasets; rerun with APPLY=1 to delete"
fi
