#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (C) 2026 Mark Ivanovskyy
"""Download selected files from a Hugging Face dataset with size/SHA-256 checks."""

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

API = "https://huggingface.co/api/datasets"
RESOLVE = "https://huggingface.co/datasets/{repo}/resolve/main/{path}"


def token():
    env = os.environ.get("HF_TOKEN", "").strip()
    if env:
        return env
    path = Path.home() / ".cache" / "huggingface" / "token"
    if path.exists():
        return path.read_text().strip()
    return ""


def api_json(url, headers):
    files = []
    while url:
        r = requests.get(url, headers=headers, timeout=60)
        r.raise_for_status()
        data = r.json()
        if not isinstance(data, list):
            raise SystemExit(f"unexpected API response from {url}")
        files.extend(data)
        link = r.headers.get("link", "")
        url = None
        if 'rel="next"' in link:
            url = link.split("<", 1)[1].split(">", 1)[0]
    return files


def select_files(entries, includes, max_files=0, max_bytes=0):
    selected = []
    total = 0
    for entry in entries:
        if entry.get("type") != "file":
            continue
        path = entry.get("path", "")
        if includes and not any(fnmatch.fnmatch(path, pat) for pat in includes):
            continue
        size = int(entry.get("size") or 0)
        if max_files and len(selected) >= max_files:
            break
        if max_bytes and total + size > max_bytes:
            continue
        selected.append(entry)
        total += size
    return selected, total


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def remote_sha(entry):
    oid = (entry.get("lfs") or {}).get("oid") or ""
    return oid.lower() if len(oid) == 64 else ""


def human(n):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if n < 1024 or unit == "TiB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024
    return f"{n:.1f} TiB"


def download(repo, entry, dest, headers):
    path = entry["path"]
    size = int(entry.get("size") or 0)
    expected = remote_sha(entry)
    target = Path(dest) / path
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists() and target.stat().st_size == size:
        if not expected or sha256(target) == expected:
            print(f"skip {path} ({human(size)})", flush=True)
            return target, expected or sha256(target)

    part = target.with_suffix(target.suffix + ".part")
    part.unlink(missing_ok=True)
    url = RESOLVE.format(repo=repo, path=path)
    for attempt in range(1, 6):
        start = part.stat().st_size if part.exists() else 0
        h = dict(headers)
        if start:
            h["Range"] = f"bytes={start}-"
        try:
            with requests.get(url, headers=h, stream=True, timeout=120) as r:
                if r.status_code == 416 and start == size:
                    break
                r.raise_for_status()
                mode = "ab" if start and r.status_code == 206 else "wb"
                if mode == "wb":
                    start = 0
                done = start
                last = time.time()
                with open(part, mode) as f:
                    for chunk in r.iter_content(1 << 20):
                        if not chunk:
                            continue
                        f.write(chunk)
                        done += len(chunk)
                        if time.time() - last > 10:
                            print(f"  {path}: {human(done)} / {human(size)}", flush=True)
                            last = time.time()
            if part.stat().st_size == size:
                break
        except (requests.RequestException, OSError) as exc:
            print(f"  {path}: attempt {attempt} failed: {exc}", flush=True)
        time.sleep(15)
    else:
        raise SystemExit(f"could not download {path}")

    actual = sha256(part)
    if expected and actual != expected:
        part.unlink(missing_ok=True)
        raise SystemExit(f"sha256 mismatch for {path}: {actual} != {expected}")
    part.replace(target)
    print(f"ok {path} ({human(size)}, sha256 {actual[:16]})", flush=True)
    return target, actual


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("repo", help="Hugging Face dataset id, e.g. owner/name")
    ap.add_argument("--dest", required=True, help="destination directory")
    ap.add_argument("--include", action="append", default=[], help="glob to include (repeatable)")
    ap.add_argument("--max-files", type=int, default=0, help="stop after N files (0 = all)")
    ap.add_argument("--max-bytes", type=int, default=0, help="skip files beyond this total (0 = all)")
    ap.add_argument("--license", default="", help="licence recorded in the manifest")
    ap.add_argument("--manifest", default="", help="manifest path (default DEST/manifest.json)")
    ap.add_argument("--dry-run", action="store_true", help="list the selection without downloading")
    args = ap.parse_args()

    headers = {}
    tok = token()
    if tok:
        headers["Authorization"] = f"Bearer {tok}"

    info = requests.get(f"{API}/{args.repo}", headers=headers, timeout=60)
    info.raise_for_status()
    meta = info.json()
    license_name = args.license or (meta.get("cardData") or {}).get("license") or "unknown"
    entries = api_json(f"{API}/{args.repo}/tree/main?recursive=true&expand=true", headers)
    selected, total = select_files(entries, args.include, args.max_files, args.max_bytes)
    if not selected:
        raise SystemExit("no files match the selection")

    print(f"repo {args.repo} at {meta.get('sha', '')[:12]}, licence {license_name}")
    print(f"{len(selected)} file(s), {human(total)}")
    for entry in selected:
        print(f"  {entry['path']}  {human(int(entry.get('size') or 0))}  {remote_sha(entry)[:16]}")
    if args.dry_run:
        return

    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(dest).free
    if free < total + (2 << 30):
        raise SystemExit(f"need {human(total + (2 << 30))} free, found {human(free)}")

    records = []
    for entry in selected:
        path, digest = download(args.repo, entry, dest, headers)
        records.append({
            "path": entry["path"],
            "size": int(entry.get("size") or 0),
            "sha256": digest,
            "file": str(path),
        })

    manifest = {
        "repo": args.repo,
        "revision": meta.get("sha"),
        "license": license_name,
        "created_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "files": records,
        "total_bytes": sum(r["size"] for r in records),
    }
    out = Path(args.manifest) if args.manifest else dest / "manifest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"manifest {out}")


if __name__ == "__main__":
    main()
