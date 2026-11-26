#!/bin/bash
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
#
# Upload all local acquired data to Kaggle datasets, then clean local.
# Safeguard A: no local file is deleted until the remote copy has been
# downloaded again and its SHA-256 and size match the local file.
# Existing datasets are verified, not recreated; a mismatch triggers a new
# dataset version, not a create call.
#
# Overrides used by tests and callers:
#   ACQUIRED_ROOT  directory holding the per-category folders (default data/acquired)
#   KAGGLE_CLI     kaggle executable (default .venv/bin/kaggle)

set -euo pipefail
cd "$(dirname "$0")/.."

ACQUIRED=${ACQUIRED_ROOT:-data/acquired}
KAGGLE=${KAGGLE_CLI:-.venv/bin/kaggle}
UPLOADED_LOG="$ACQUIRED/master/uploaded_datasets.txt"
VERIFICATION_LOG="$ACQUIRED/master/verification_$(date -u +%Y%m%d-%H%M%S).log"
mkdir -p "$ACQUIRED/master"
touch "$UPLOADED_LOG"

LOG="kaggle-out/upload-$(date -u +%Y%m%d-%H%M%S).log"
export LOG
mkdir -p kaggle-out

. kaggle/lib.sh

say "=== UPLOAD ALL ACQUIRED DATA TO KAGGLE (Safeguard A) ==="

verify_log() {
    echo "$(TZ=Europe/Berlin date '+%F %H:%M:%S') $*" >> "$VERIFICATION_LOG"
}

license_for() {
    case "$1" in
        fishtest|lc0|lichess|fishnet|games) echo "CC0-1.0" ;;
        *) echo "MIT" ;;
    esac
}

dataset_exists() {
    local slug="$1"
    local attempt=1
    while [ "$attempt" -le 3 ]; do
        if "$KAGGLE" datasets status "markthegamer108/$slug" >/dev/null 2>&1; then
            return 0
        fi
        attempt=$((attempt + 1))
        [ "$attempt" -le 3 ] && sleep 2
    done
    return 1
}

verify_remote_integrity() {
    local slug="$1" local_file="$2"
    local base
    base=$(basename "$local_file")
    verify_log "VERIFY: $slug / $base"
    local tmp_dir
    tmp_dir=$(mktemp -d)
    local tmp_file="$tmp_dir/$base"
    local attempt=1 download_ok=0
    while [ "$attempt" -le 3 ]; do
        if "$KAGGLE" datasets download -d "markthegamer108/$slug" -f "$base" -p "$tmp_dir" --force 2>&1 | tail -5; then
            download_ok=1
            break
        fi
        attempt=$((attempt + 1))
        [ "$attempt" -le 3 ] && sleep 3
    done
    if [ "$download_ok" -ne 1 ] || [ ! -f "$tmp_file" ]; then
        verify_log "DOWNLOAD_FAILED: $slug / $base"
        rm -rf "$tmp_dir"
        return 1
    fi
    local local_hash remote_hash local_size remote_size
    local_hash=$(sha256sum "$local_file" | cut -d' ' -f1)
    remote_hash=$(sha256sum "$tmp_file" | cut -d' ' -f1)
    local_size=$(stat -c%s "$local_file")
    remote_size=$(stat -c%s "$tmp_file")
    if [ "$local_hash" = "$remote_hash" ] && [ "$local_size" = "$remote_size" ]; then
        verify_log "VERIFIED: $slug / $base hash ${local_hash:0:16} size $local_size"
        rm -rf "$tmp_dir"
        return 0
    fi
    verify_log "MISMATCH: $slug / $base local $local_hash $local_size remote $remote_hash $remote_size"
    rm -rf "$tmp_dir"
    return 1
}

write_metadata() {
    local dir="$1" slug="$2" license="$3" description="$4"
    cat > "$dir/dataset-metadata.json" <<META
{"title":"$slug","id":"markthegamer108/$slug","licenses":[{"name":"$license"}],"description":"$description"}
META
    printf '%s\n' "$description" > "$dir/LICENSE"
}

upload_or_verify_file() {
    local file="$1" category="$2"
    local base slug license description
    base=$(basename "$file")
    slug="nexarch-${category}-${base%.*}"
    slug=$(echo "$slug" | tr '[:upper:]' '[:lower:]' | sed 's/[^a-z0-9-]/-/g' | cut -c1-60)
    license=$(license_for "$category")
    description="Nexarch 32-byte position format, category $category. Source data and licences are listed in CREDITS.md and DATA.md at https://github.com/Markthegamer108/nexarch. Built and verified by the Nexarch data pipeline."

    if ! validate_download "$file"; then
        say "  INVALID $file: refusing to upload"
        verify_log "INVALID: $file"
        return 1
    fi

    if grep -q "^$slug$" "$UPLOADED_LOG" 2>/dev/null; then
        say "  Skip $slug (recorded as uploaded)"
        verify_log "SKIP: $slug"
        return 0
    fi

    say "  Processing $file -> markthegamer108/$slug"
    verify_log "PROCESS: $file -> $slug ($license)"

    local exists=0
    if dataset_exists "$slug"; then
        exists=1
        say "    Dataset exists, verifying integrity..."
        if verify_remote_integrity "$slug" "$file"; then
            say "    Remote verified, deleting local"
            verify_log "VERIFIED_EXISTING: $slug"
            rm -f "$file"
            echo "$slug" >> "$UPLOADED_LOG"
            return 0
        fi
        say "    Remote mismatch, uploading a new version"
    else
        say "    Dataset not found, creating"
    fi

    local ds_dir
    ds_dir=$(mktemp -d)
    cp "$file" "$ds_dir/$base"
    write_metadata "$ds_dir" "$slug" "$license" "$description"

    local ok=0
    if [ "$exists" -eq 1 ]; then
        if "$KAGGLE" datasets version -p "$ds_dir" -m "verified re-upload" 2>&1 | tail -3; then
            ok=1
        fi
    else
        if "$KAGGLE" datasets create -p "$ds_dir" --public 2>&1 | tail -3; then
            ok=1
        fi
    fi
    if [ "$ok" -ne 1 ]; then
        say "    Upload FAILED, keeping local"
        verify_log "UPLOAD_FAILED: $slug"
        rm -rf "$ds_dir"
        return 1
    fi

    say "    Uploaded, verifying remote copy before deleting local"
    sleep 5
    if verify_remote_integrity "$slug" "$file"; then
        say "    Verification passed, deleting local"
        verify_log "VERIFIED_NEW: $slug"
        rm -f "$file"
        echo "$slug" >> "$UPLOADED_LOG"
        rm -rf "$ds_dir"
        return 0
    fi
    say "    Verification FAILED, keeping local"
    verify_log "UPLOAD_VERIFICATION_FAILED: $slug"
    rm -rf "$ds_dir"
    return 1
}

for cat in fishtest lc0 nets games seer ethereal distilled; do
    dir="$ACQUIRED/$cat"
    [ -d "$dir" ] || continue
    say "--- Category: $cat ---"
    verify_log "CATEGORY: $cat"
    for f in "$dir"/*; do
        [ -f "$f" ] || continue
        [[ "$f" == *.py ]] && continue
        [[ "$f" == *.sh ]] && continue
        upload_or_verify_file "$f" "$cat" || true
        sleep 1
    done
done

say "=== UPLOAD COMPLETE ==="
say "Verification log: $VERIFICATION_LOG"
say "Local space:"
du -sh "$ACQUIRED" 2>/dev/null

verify_log "=== FINAL MANIFEST ($(wc -l < "$UPLOADED_LOG") datasets) ==="
while read -r slug; do
    verify_log "UPLOADED: $slug"
done < "$UPLOADED_LOG"
