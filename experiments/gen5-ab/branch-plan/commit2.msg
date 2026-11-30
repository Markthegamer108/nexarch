Gen 5 A/B: fixed-step trainer, two-arm Kaggle job, frozen A/B evaluation

- trainer/train.py: --total-steps N and --snapshot-steps (writes OUT.sSTEP.pt). With
  --total-steps the cosine spans exactly N steps, training stops at N, and resume refuses a
  different N. Defaults unchanged.
- tests/test_total_steps.py (new) and tests/test_checkpoint_recovery.py (fixed-step resume).
- kaggle/train-g5-ab.sh: one session on two T4s.
  - Arm A is the h1024 run: Gen 4 start, 26-file corpus. Arm B is arm A plus the 100M pilot.
  - 750,000 steps each, with snapshots at 25/50/75%.
  - Every input is checked against embedded pins; nnuecheck 100; artifacts.sha256.
- kaggle/launch-train-g5-ab.sh: dry run by default. --collect verifies artifacts.sha256.
  --push requires:
  - a clean bundled tree and engine/ equal to 0bc1f5d;
  - the pilot dataset ready;
  - at least 720 min of quota and an unused kernel name.
- experiments/gen5-ab/eval/: two frozen evaluation sets.
  - eval-g5-ab: eval-g5-unseen minus the 76 positions that occur in the pilot; 201,441
    positions, sha256 b8441f46...
  - nodes5000 endgame probe: 1,000 positions, graded twice by SF19 with identical results.
- experiments/gen5-ab/: upload checklist for the private pilot dataset, and this branch plan.
- docs/justification-h1024.md: section 9, the A/B addendum.
- docs/go-no-go-h1024.md: notes that the launch configuration is superseded.

Nothing was launched. engine/ equals 0bc1f5d.
