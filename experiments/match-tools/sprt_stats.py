"""SPRT statistics for paired (pentanomial) engine matches.

Two log-likelihood-ratio statistics for H0: elo = elo0 vs H1: elo = elo1 (logistic Elo), computed from
per-pair scores in {0, 0.25, 0.5, 0.75, 1}:

* ``llr_approx`` -- normal approximation on pair scores. This is the statistic sprt_match.py has always
  used; it remains the default so earlier runs are reproducible.
* ``llr_exact``  -- generalised SPRT with the multinomial likelihood: under each hypothesis the pentanomial
  distribution is the maximum-likelihood estimate subject to the mean pair score equalling the expected
  score of that hypothesis. LLR = sum_i n_i * log(p1_i / p0_i).

The constrained MLE has the form p_i = f_i / (1 + lam * (x_i - s)) (Lagrange condition), where f are the
observed frequencies; lam is found by bisection. If the observed outcomes do not straddle the hypothesised
mean (e.g. every pair drawn), the constrained MLE does not exist and the LLR is reported as 0.
"""
import math

XS = (0.0, 0.25, 0.5, 0.75, 1.0)


def expected_score(elo):
    return 1.0 / (1.0 + 10.0 ** (-elo / 400.0))


def pentanomial(pair_scores):
    return [sum(1 for x in pair_scores if abs(x - k / 4) < 1e-9) for k in range(5)]


def llr_approx(pair_scores, elo0, elo1):
    n = len(pair_scores)
    if n < 2:
        return 0.0
    mu = sum(pair_scores) / n
    var = sum((x - mu) ** 2 for x in pair_scores) / n
    if var <= 0:
        return 0.0
    s0, s1 = expected_score(elo0), expected_score(elo1)
    return n * (s1 - s0) * (2 * mu - s0 - s1) / (2 * var)


def constrained_mle(counts, s, xs=XS):
    """Maximum-likelihood distribution over xs with mean s, given outcome counts. None if infeasible."""
    n = sum(counts)
    support = [x for x, c in zip(xs, counts) if c]
    if n == 0 or not (min(support) < s < max(support)):
        return None
    f = [c / n for c in counts]
    lo = -1.0 / (max(support) - s)   # keep 1 + lam*(x - s) > 0 on the support
    hi = 1.0 / (s - min(support))
    eps = 1e-12
    lo, hi = lo + eps * abs(lo), hi - eps * abs(hi)
    for _ in range(300):  # g(lam) = sum f (x-s)/(1+lam(x-s)) is strictly decreasing
        lam = (lo + hi) / 2
        g = sum(fi * (x - s) / (1 + lam * (x - s)) for fi, x in zip(f, xs) if fi)
        if g > 0:
            lo = lam
        else:
            hi = lam
    lam = (lo + hi) / 2
    p = [fi / (1 + lam * (x - s)) if fi else 0.0 for fi, x in zip(f, xs)]
    total = sum(p)
    return [x / total for x in p]


def llr_exact_counts(counts, elo0, elo1, xs=XS):
    p0 = constrained_mle(counts, expected_score(elo0), xs)
    p1 = constrained_mle(counts, expected_score(elo1), xs)
    if p0 is None or p1 is None:
        return 0.0
    return sum(c * math.log(a / b) for c, a, b in zip(counts, p1, p0) if c)


def llr_exact(pair_scores, elo0, elo1):
    if len(pair_scores) < 2:
        return 0.0
    return llr_exact_counts(pentanomial(pair_scores), elo0, elo1)


def llr(pair_scores, elo0, elo1, method="approx"):
    if method == "approx":
        return llr_approx(pair_scores, elo0, elo1)
    if method == "exact":
        return llr_exact(pair_scores, elo0, elo1)
    raise ValueError(f"unknown LLR method {method!r}")
