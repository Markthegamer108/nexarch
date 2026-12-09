# SPSA validation run 1 — STOPPED, undecided (do not adopt)

- 917 pairs of a 1,500 cap. Exact LLR **+0.645** (accept +2.944 / reject -2.944): undecided.
- Pentanomial [8, 212, 456, 221, 20]; time forfeits **0**.
- Point estimate is ~+6 Elo but the 95% CI crosses zero, and the LLR *fell* from +2.76 (p730) to +0.65.
  The early +12 was momentum, not signal. There is **no confirmed gain**, so the 19 tuned values in
  `experiments/spsa/README.md` stay **unadopted** (a cheap adoption A/B is the only way to settle it).
- Stopped to give the cores to the 3-TC SF19 matrix (bullet/blitz/classical), which is the real goal.
