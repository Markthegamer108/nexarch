# g5-ab branch plan (prepared, not created)

**Status 2026-11-30: nothing has been created, staged or committed.** Creating the branch and making the two
commits needs explicit approval. So does every later step: the upload (`UPLOAD-CHECKLIST.md`) and the launch.

## 1. Shape

- **Base and location.** Branch `g5-ab` from release `0bc1f5d` (= `main`), checked out as a new worktree at
  `/home/mark/projects/nexarch-g5ab`. The current tree is not touched: `nexarch-search-investigation` at
  `7a0cad5`, with the E2-TM engine build.
- **Why `0bc1f5d` and not `HEAD`.**
  - `HEAD` changes `engine/src` (E2-TM: `search.cpp`, `search.h`, `uci.cpp`) and adds
    `openings/noob_3moves.epd`.
  - `kaggle/launch-train-g5-ab.sh --push` refuses unless `engine/Makefile` and `engine/src` equal `0bc1f5d`.
  - E2-TM stays unmerged.
- **The four modified tracked files** apply unchanged: `trainer/train.py`, `tests/test_checkpoint_recovery.py`,
  `DATA.md` and `docs/data-sources.md`. So do the two edited h1024 docs. All six are identical on `0bc1f5d`
  and `HEAD`.
- **Two commits:**
  1. data provenance;
  2. the A/B code, the frozen evaluation and the docs.
- **Copying.** Files are copied byte for byte from the current tree. The copy is checked against
  `branch-plan/commit1.sha256` and `commit2.sha256` before staging. After committing, the committed bytes are
  checked again (check C2).

## 2. Commit 1: data provenance

166 files, 4.73 MB. Message: `branch-plan/commit1.msg`.

| path | files | bytes | of which force-added |
|---|---:|---:|---:|
| `experiments/GEN5-NEXT-DATA-SOURCES.md` | 1 | 14,373 | — |
| `experiments/GEN5-T91-PREACQUISITION-AUDIT.md` | 1 | 25,732 | — |
| `experiments/GEN5-MB-PREACQUISITION-AUDIT.md` | 1 | 25,778 | — |
| `experiments/GEN5-MB-PILOT-PLAN.md` | 1 | 19,054 | — |
| `experiments/t91-audit/` | 21 | 73,108 | 6 |
| `experiments/mb-audit/` | 22 | 159,223 | 5 |
| `experiments/mb-calibration/` | 30 | 2,908,657 | 12 |
| `experiments/mb-pilot/` | 87 | 1,489,470 | 11 |
| `DATA.md` (modified) | 1 | 4,951 | — |
| `docs/data-sources.md` (modified) | 1 | 7,424 | — |

## 3. Commit 2: A/B code, frozen evaluation, docs

62 files, about 9.0 MB. Message: `branch-plan/commit2.msg`.

| path | files | bytes | of which force-added |
|---|---:|---:|---:|
| `trainer/train.py` (modified) | 1 | 24,897 | — |
| `tests/test_total_steps.py` (new), `tests/test_checkpoint_recovery.py` (modified) | 2 | 14,358 | — |
| `kaggle/train-g5-ab.sh`, `kaggle/launch-train-g5-ab.sh` (new, mode 755) | 2 | 21,584 | — |
| `experiments/gen5-ab/eval/` (scripts, `eval-g5-ab.json`, `eval-g5-ab.bin`) | 4 | 6,473,979 | 1 |
| `experiments/gen5-ab/eval/nodes5000-endgame/` | 44 | 2,412,289 | 22 |
| `experiments/gen5-ab/UPLOAD-CHECKLIST.md`, `BRANCH-PLAN.md` | 2 | — | — |
| `experiments/gen5-ab/branch-plan/` (two messages, two lists, `clean-checkout-checks.sh`) | 5 | — | — |
| `docs/justification-h1024.md` (§9 addendum), `docs/go-no-go-h1024.md` (superseded note) | 2 | 22,529 | — |

**Force-added files.** 57 files across both commits need `git add -f`: 34 in commit 1 and 23 in commit 2,
11.2 MB in total. They are gitignored as `*.bin`, `*.npz`, `*.npy` and `*.log`.
- `g4_verify.py` and the eval manifests hash them, so a clean checkout needs them for checks C7a and C7b.
- The 6.4 MB `eval-g5-ab.bin` is the frozen A/B evaluation set itself.
- Only the two `__pycache__/*.pyc` files are left out.

**The lists are the exact file sets.**
- `commit1.sha256` and `commit2.sha256` give the exact file set of each commit.
- Each line is a sha256sum line: the 64-character hash, two spaces, then the path from character 67.
- The `branch-plan/` files are committed in commit 2 but are not in either list, because a list cannot contain
  its own hash.

## 4. Not on the branch

| path | why |
|---|---|
| E2-TM `engine/src` changes, `openings/noob_3moves.epd`, `experiments/{e2tm,stage1,match,baseline,tactics,test-positions}/`, `experiments/*e2tm*`, `REPORT-stage1.md`, `PROTOCOL-search.md` | search-investigation work, which stays on `nexarch-search-investigation` |
| `experiments/GEN5-{ADDITIONAL-DATA-SOURCES,CHSM8-LABEL-QUALITY,LICHESS-STANDARD-GAMES-AUDIT,LICHESS-STANDARD-GAMES-PILOT}.md`, `experiments/pilot/` | the separate Lichess standard-games and CHSM8 workstream |
| `experiments/bin/` | binaries; the release binary is recorded by hash |
| `data/`, `engines/`, `nets/*.pt`, `~/.cache/nexarch-mb-pilot/**` | local data or on Kaggle; pinned by hash in the manifests |

**Accepted dangling references on the branch:**
- `GEN5-NEXT-DATA-SOURCES.md` → `GEN5-CHSM8-LABEL-QUALITY.md`, which belongs to the other workstream.
- `GEN5-MB-PILOT-PLAN.md` §7 → `experiments/REPORT-stage1.md` and `experiments/stage1/`.
  - These Stage 1 checks run after training from the investigation branch's files.
  - So does the SPRT harness, `experiments/match/`.

**Local inputs the branch refers to but does not contain.** All are gitignored. The check script links them
from the main tree:
- `data/eval/holdout-audit.json`, needed by the launcher's pin check;
- `nets/nexarch-g4.pt`, needed by the launcher's pin check;
- `engines/bin/stockfish`, needed by `g4_verify.py`;
- `data/data-g4a-2026-11-24.bin` and `data/smoke.bin`. Without them the trainer tests skip silently, so check
  C3 fails on any skip.

**Local paths.** 50 committed files record absolute paths under `/home/mark/.cache/`. That is fine on a local
branch. They would become visible if the branch were ever pushed to a public remote. No secrets, tokens or
email addresses were found in the planned files.

## 5. Commands (only after approval)

Run in bash:

```bash
R=/home/mark/projects/nexarch W=/home/mark/projects/nexarch-g5ab P=/home/mark/projects/nexarch/experiments/gen5-ab/branch-plan
cd "$R"
# 0. preconditions: each must pass silently
git cat-file -e '0bc1f5d^{commit}'
! git show-ref --quiet refs/heads/g5-ab                          # the branch does not exist yet
[ ! -e "$W" ]                                                     # the worktree path is free
sha256sum -c --quiet "$P/commit1.sha256" "$P/commit2.sha256"      # no planned file changed since the plan
# 1. the branch, in a new worktree; the current tree is not touched
git worktree add -b g5-ab "$W" 0bc1f5d
# 2. commit 1: copy, verify, stage exactly the list (no output from diff), commit
cut -c67- "$P/commit1.sha256" | tar -cf - -T - | tar -xpf - -C "$W"
(cd "$W" && sha256sum -c --quiet "$P/commit1.sha256")
cut -c67- "$P/commit1.sha256" | git -C "$W" --literal-pathspecs add -f --pathspec-from-file=-
diff <(git -C "$W" diff --cached --name-only | LC_ALL=C sort) <(cut -c67- "$P/commit1.sha256" | LC_ALL=C sort)
git -C "$W" commit -q -F "$P/commit1.msg"
# 3. commit 2: the same, plus the branch-plan/ files
c2() { cut -c67- "$P/commit2.sha256"; find experiments/gen5-ab/branch-plan -type f; }
c2 | tar -cf - -T - | tar -xpf - -C "$W"
(cd "$W" && sha256sum -c --quiet "$P/commit2.sha256")
c2 | git -C "$W" --literal-pathspecs add -f --pathspec-from-file=-
diff <(git -C "$W" diff --cached --name-only | LC_ALL=C sort) <(c2 | LC_ALL=C sort)
git -C "$W" commit -q -F "$P/commit2.msg"
# 4. clean-checkout checks (section 6): about 4 minutes
bash "$P/clean-checkout-checks.sh" "$W" "$R"
```

If any planned file is changed on purpose before committing, regenerate both lists from the repository root.
Then re-run step 0.

```bash
list() { { git add --dry-run -- "$@" | sed -n "s/^add '\(.*\)'$/\1/p"
           git status --porcelain --ignored --untracked-files=all -- "$@" | sed -n 's/^!! //p' | grep -v '/__pycache__/'
         } | grep -v '^experiments/gen5-ab/branch-plan/' | LC_ALL=C sort -u | xargs -d '\n' sha256sum; }
list experiments/GEN5-NEXT-DATA-SOURCES.md experiments/GEN5-T91-PREACQUISITION-AUDIT.md \
     experiments/GEN5-MB-PREACQUISITION-AUDIT.md experiments/GEN5-MB-PILOT-PLAN.md experiments/t91-audit \
     experiments/mb-audit experiments/mb-calibration experiments/mb-pilot DATA.md docs/data-sources.md \
     > experiments/gen5-ab/branch-plan/commit1.sha256
list trainer/train.py tests/test_total_steps.py tests/test_checkpoint_recovery.py kaggle/train-g5-ab.sh \
     kaggle/launch-train-g5-ab.sh experiments/gen5-ab docs/justification-h1024.md docs/go-no-go-h1024.md \
     > experiments/gen5-ab/branch-plan/commit2.sha256
```

## 6. Clean-checkout checks

`branch-plan/clean-checkout-checks.sh W R` runs all of these. It prints PASS or FAIL for each and exits 0 only
if all pass. It contacts, pushes and commits nothing.

| check | requirement |
|---|---|
| C1a–b | On branch `g5-ab`, exactly two commits on top of `0bc1f5d` |
| C1c | No uncommitted changes to tracked files |
| C1d | The launcher's bundled paths are clean: `engine/Makefile engine/src trainer tools kaggle nets openings` |
| C1e | `engine/Makefile` and `engine/src` equal `0bc1f5d` |
| C1f | The files changed against `0bc1f5d` are exactly the two lists plus `branch-plan/` (228 files) |
| C2 | `git archive HEAD` content matches `commit1.sha256` and `commit2.sha256` byte for byte |
| C3 | Every `tests/test_*.py` and `tests/test_*.sh` exits 0 with no skipped test. The trainer tests need the two local data files, and `test_total_steps` test 3 compares default behaviour with `0bc1f5d`'s trainer |
| C4 | The engine builds and `perftsuite deep` passes. Bench node counts equal the release binary `experiments/bin/nexarch-base-0bc1f5d` (sha256 `d700c628…`) run the same way, with the default net and with the Gen 4 net |
| C5 | Self-test of `kaggle/train-g5-ab.sh` on a CPU fixture, with expected exits: complete 0, with `artifacts.sha256` verifying; projection stop 3; tampered file 2; unpinned extra set 2; `.train.pt` next to the start 2 |
| C6 | `kaggle/launch-train-g5-ab.sh` dry run: pins match (29 files), bundled paths clean, engine equal to `0bc1f5d`, and no "push would be refused" |
| C7a | `g4_verify.py` from the worktree: 25 of 25 |
| C7b | `eval-g5-ab.bin` = `b8441f46…`, and all 14 files of the nodes5000 endgame probe match its manifest |

The checks do not cover the remaining push-time conditions. `--push` checks them itself:
- the pilot dataset is `ready`;
- GPU quota is ≥ 720 min;
- the kernel name is unused.

## 7. Rehearsal, 2026-11-30

The plan was rehearsed without git, so no branch or commit was made:
1. `0bc1f5d` was exported with `git archive` into a scratch directory.
2. Both lists were overlaid with the copy commands above.
3. The check script was run on that tree.

| check | result |
|---|---|
| overlay | The changed and new files against `0bc1f5d` were exactly the planned files. No `0bc1f5d` file was lost, and modes were kept (755 for the kaggle scripts) |
| C2 | PASS |
| C3 | PASS: all 13 test files, including 3 + 3 trainer tests with none skipped |
| C4 | PASS: build and perft. Bench 286,546 nodes with the default net and 282,897 with the Gen 4 net, both equal to the release binary |
| C5 | PASS, all five cases (exits 0 / 3 / 2 / 2 / 2) |
| C7a | PASS, 25 of 25 |
| C7b | PASS after a fix to the check script itself: the probe manifest stores bare hashes |
| C1, C6 | not rehearsed, because both need a real commit |

The `0bc1f5d` objects for C3's test 3 were read from the main repository read-only.

The launcher dry run last ran on the current tree earlier on 2026-11-30, with the same `kaggle/` scripts
(their hashes are unchanged):
- pins matched (29 files);
- it reported the tree as not clean and the engine as different from `0bc1f5d`. Both are expected there.

## 8. After the checks

These steps need separate approvals:
1. **Upload.** Upload the pilot dataset and verify it (`UPLOAD-CHECKLIST.md`). `--push` refuses until the
   dataset is `ready`.
2. **Launch authorization.** Then, from the worktree only:
   `cd /home/mark/projects/nexarch-g5ab && bash kaggle/launch-train-g5-ab.sh --push`.
   The current tree cannot push: it is dirty and its engine is E2-TM.
3. **The worktree.** Keep it until the run is collected (`--collect`). Removing it later is a separate
   decision.
