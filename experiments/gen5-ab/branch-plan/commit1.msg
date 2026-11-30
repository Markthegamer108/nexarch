Gen 5 data provenance: T91 and master-binpacks audits, master-binpacks pilot G1-G4

- experiments/GEN5-NEXT-DATA-SOURCES.md: ranked shortlist of the next data sources.
- experiments/GEN5-T91-PREACQUISITION-AUDIT.md, experiments/t91-audit/: Lc0 T91 audit (NO-GO).
- experiments/GEN5-MB-PREACQUISITION-AUDIT.md, experiments/mb-audit/: master-binpacks audit
  (GO for a bounded pilot).
- experiments/mb-calibration/: per-file SF19 calibrations (20k nodes) of three master-binpacks
  files.
- experiments/GEN5-MB-PILOT-PLAN.md, experiments/mb-pilot/: the 100M-position pilot.
  - G1: byte ranges.
  - G2: dedup to 60,000,000 wrongIsRight + 40,000,000 nodes5000, none in the corpus.
  - G3: calibration and SF19 spot check (MAE 45.5 cp).
  - G4: pinned mixture manifest (sha256 0fb64bda..., mixture_id a7123c41...), with
    g4_verify.py passing 25/25.
- DATA.md, docs/data-sources.md: audit results and pilot status.

The 3.2 GB of pilot shards are not in git; the G4 manifest pins them by sha256. 34 small
gitignored evidence files that the manifests hash are force-added. No training was run.
