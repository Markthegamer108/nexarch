# Pilot dataset upload: ready-to-upload checklist

Dataset: `markthegamer108/nexarch-mb-pilot-100m`, **private**. It's arm B's extra input for the Gen 5 A/B.

**Status 2026-11-30: the package is staged and verified but not uploaded.** The upload needs explicit
approval. It is the only step in this file that sends data off this machine. A private dataset still leaves a
copy on Kaggle's servers.

Run every block in bash (not fish) from the repository root:

```bash
cd /home/mark/projects/nexarch
K=.venv/bin/kaggle DS=markthegamer108/nexarch-mb-pilot-100m
D=$HOME/.cache/nexarch-kds/nexarch-mb-pilot-100m L=kaggle-out/upload-nexarch-mb-pilot-100m
MAN=experiments/mb-pilot/g4/pilot-mixture-manifest.json
mkdir -p "$L"
```

## Package

`~/.cache/nexarch-kds/nexarch-mb-pilot-100m/` holds exactly six files:

| file | bytes | sha256 |
|---|---:|---|
| `pilot-wrongIsRight-60M.calibrated.bin` | 1,920,000,000 | `6533e38d5b32146369fa6bacecd12751b3381851512add3dab4ec6621bf69481` |
| `pilot-nodes5000-40M.calibrated.bin` | 1,280,000,000 | `ff657cd54678c1c55558562d702bdcbbfc5324ab75d7a11f2aa180193e1d030a` |
| `dataset-metadata.json` | 398 | `ca1dd79d213910285220ae2c379dcd7c5510a7aa9a609dc1ce359cce945ad3a1` |
| `LICENSE` (ODbL 1.0 notice) | 916 | `ba517bc99d36c40b7a058fdd652d07247acc7d542b9cf204b5097853c40d94d0` |
| `README.md` (format, provenance, hashes) | 3,239 | `c8eaa1f6397ae8456e1fa1d8c08bfd526c3140dcff64bec1660f4197e028445d` |
| `SHA256SUMS` (the two shards) | 205 | `5496b670da39b33ff95b691f33d413e5bd7ba2c6ba149ee2bfee4a9e8a28e6e6` |

- **The shards are hard links to the pinned G3 files** in `~/.cache/nexarch-mb-pilot/g3/`, not copies. The
  package cannot drift from the pins, but editing a package shard would also edit the pinned file.
- **Metadata:** title, subtitle, description and licence `ODbL-1.0`. It has no `isPrivate` field;
  `datasets create` sets privacy.
- **Checks already run on 2026-11-30:**
  - both shard hashes match the pins;
  - `g4_verify.py` passes 25/25;
  - a full scan found 0 records with flags ≠ 0, result > 2 or side to move > 1.

## A. Before the upload

Every line must give the result in its comment.

```bash
# A1 the package is unchanged
ls -1 "$D" | wc -l                                                      # 6
sha256sum "$D"/{dataset-metadata.json,LICENSE,README.md,SHA256SUMS}     # the four hashes in the table
# A2 the shards match the pins and are still the G3 files (each inode appears twice)
(cd "$D" && sha256sum -c SHA256SUMS)                                    # OK, OK
stat -c '%i %n' "$D"/*.bin ~/.cache/nexarch-mb-pilot/g3/pilot-*.calibrated.bin
# A3 the G4 manifest and its verifier (about 2 minutes)
sha256sum "$MAN"                                                        # 0fb64bda4a0d51ef…
.venv/bin/python -I experiments/mb-pilot/g4_verify.py . "$MAN" "$L/g4-verify-before.json" \
  > "$L/g4-verify-before.out" 2>&1; echo "exit $?"                       # exit 0
python3 -I -c 'import json, sys; r = json.load(open(sys.argv[1])); print(r["all_checks_pass"], sum(r["checks"].values()), "of", len(r["checks"]))' "$L/g4-verify-before.json"   # True 25 of 25
# A4 the slug is unused
$K datasets status "$DS"                                                # must fail: not found
# A5 room for the read-back copy (3.2 GB) on the same disk
df -h "$HOME/.cache"
```

## B. Upload (private)

```bash
$K datasets create -p "$D" 2>&1 | tee "$L/create.log"     # must print "Your private Dataset is being created"
```

If it says `public`, stop and make the dataset private on the Kaggle website before doing anything else.

Do **not**:
- add `-u` or `--public`;
- use `kaggle/upload-all-to-kaggle.sh`, which always passes `--public`;
- run `kaggle datasets metadata --update` on this dataset. Kaggle CLI 2.2.5 sends `isPrivate: false` whenever
  the metadata file lacks `"isPrivate": true`.

## C. After the upload

All of these must pass before any launch.

```bash
# C1 processing has finished
$K datasets status "$DS"                                                # repeat until: ready
# C2 the dataset is private
M=$(mktemp -d) && $K datasets metadata "$DS" -p "$M" > /dev/null && python3 -I -c 'import json, sys; m = json.load(open(sys.argv[1])); print("isPrivate:", (m.get("info") or m).get("isPrivate"))' "$M/dataset-metadata.json"   # isPrivate: True
# C3 the remote file list
$K datasets files "$DS" | tee "$L/files.txt"     # 5 files: the two .bin, LICENSE, README.md, SHA256SUMS
# C4 read-back: download both shards into a new directory and check them against the pins
R=$(mktemp -d "$HOME/.cache/nexarch-readback.XXXXXX")
for f in pilot-wrongIsRight-60M.calibrated.bin pilot-nodes5000-40M.calibrated.bin; do
  $K datasets download "$DS" -f "$f" -p "$R" -o
  [ -f "$R/$f" ] || unzip -q -o "$R/$f.zip" -d "$R"                    # in case Kaggle serves it zipped
done
(cd "$R" && sha256sum -c "$D/SHA256SUMS") | tee "$L/readback.txt"       # OK, OK
stat -c '%s %n' "$R"/*.bin | tee -a "$L/readback.txt"                   # 1920000000, 1280000000
# C5 the local pins are unchanged after the upload
.venv/bin/python -I experiments/mb-pilot/g4_verify.py . "$MAN" "$L/g4-verify-after.json" \
  > "$L/g4-verify-after.out" 2>&1; echo "exit $?"                        # exit 0 (25 of 25, as in A3)
# C6 only after C4 printed OK twice: remove the read-back copy
rm -rf "$R"
```

## Done when

All of the following hold:
- C1 prints `ready`;
- C2 prints `isPrivate: True`;
- C3 lists five files;
- C4 prints `OK` for both shards, at sizes 1,920,000,000 and 1,280,000,000;
- A3 and C5 both pass 25/25.

The results stay in `kaggle-out/upload-nexarch-mb-pilot-100m/`, which git ignores. Later checks:
- `kaggle/launch-train-g5-ab.sh --push` refuses unless `datasets status` prints `ready`.
- `kaggle/train-g5-ab.sh` checks both shards against the same SHA-256 pins before it trains anything.

If any check fails, do not launch. Deleting or replacing a failed dataset is a separate decision.

The transfer is about 3.2 GB up and 3.2 GB down, roughly 9 minutes each way at 50 Mbit/s.
