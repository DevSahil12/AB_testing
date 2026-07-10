"""
ab_stats.py
-----------
Pure-Python statistical engine for the A/B framework. No hidden magic:
every formula is a standard, citable test so results are explainable on
the spot (Section 4: "Sourcing & trust").
"""

import math
from dataclasses import dataclass
from typing import Optional


@dataclass
class ProportionTestResult:
    n_control: int
    x_control: int
    n_treatment: int
    x_treatment: int
    p_control: float
    p_treatment: float
    abs_lift: float
    rel_lift_pct: float
    z: float
    p_value: float
    ci_low: float
    ci_high: float
    significant: bool
    underpowered: bool
    min_recommended_n_per_arm: int


def two_proportion_ztest(n_control: int, x_control: int, n_treatment: int,
                          x_treatment: int, alpha: float = 0.05,
                          mde: float = 0.02) -> ProportionTestResult:
    """Two-sided two-proportion z-test (pooled variance under H0), plus a
    95% CI for the difference (unpooled variance, standard practice for CI).
    """
    p_c = x_control / n_control if n_control else 0.0
    p_t = x_treatment / n_treatment if n_treatment else 0.0
    p_pool = (x_control + x_treatment) / (n_control + n_treatment) if (n_control + n_treatment) else 0.0

    se_pool = math.sqrt(p_pool * (1 - p_pool) * (1 / n_control + 1 / n_treatment)) if n_control and n_treatment else 0.0
    z = (p_t - p_c) / se_pool if se_pool > 0 else 0.0
    p_value = 2 * (1 - _norm_cdf(abs(z))) if se_pool > 0 else 1.0

    se_unpool = math.sqrt(p_c * (1 - p_c) / n_control + p_t * (1 - p_t) / n_treatment) if n_control and n_treatment else 0.0
    diff = p_t - p_c
    ci_low = diff - 1.96 * se_unpool
    ci_high = diff + 1.96 * se_unpool

    rel_lift = (diff / p_c * 100) if p_c > 0 else 0.0

    # Minimum sample size per arm for the stated MDE at alpha=0.05, power=0.8
    p_bar = p_c if p_c > 0 else 0.2
    z_alpha, z_beta = 1.96, 0.84
    min_n = math.ceil(
        2 * p_bar * (1 - p_bar) * ((z_alpha + z_beta) ** 2) / (mde ** 2)
    ) if mde > 0 else 0

    return ProportionTestResult(
        n_control=n_control, x_control=x_control,
        n_treatment=n_treatment, x_treatment=x_treatment,
        p_control=p_c, p_treatment=p_t,
        abs_lift=diff, rel_lift_pct=rel_lift,
        z=z, p_value=p_value, ci_low=ci_low, ci_high=ci_high,
        significant=(p_value < alpha),
        underpowered=(n_control < min_n or n_treatment < min_n),
        min_recommended_n_per_arm=min_n,
    )


@dataclass
class TTestResult:
    n_control: int
    n_treatment: int
    mean_control: float
    mean_treatment: float
    diff: float
    t_stat: float
    p_value: float
    significant: bool


def welch_ttest(sample_control, sample_treatment, alpha: float = 0.05) -> TTestResult:
    """Welch's t-test (unequal variance) for a continuous metric like revenue."""
    n1, n2 = len(sample_control), len(sample_treatment)
    if n1 < 2 or n2 < 2:
        return TTestResult(n1, n2, 0, 0, 0, 0, 1.0, False)

    m1, m2 = sum(sample_control) / n1, sum(sample_treatment) / n2
    v1 = sum((x - m1) ** 2 for x in sample_control) / (n1 - 1)
    v2 = sum((x - m2) ** 2 for x in sample_treatment) / (n2 - 1)

    se = math.sqrt(v1 / n1 + v2 / n2)
    t_stat = (m2 - m1) / se if se > 0 else 0.0

    # Welch-Satterthwaite df, then normal approx for the p-value (n is large here)
    p_value = 2 * (1 - _norm_cdf(abs(t_stat))) if se > 0 else 1.0

    return TTestResult(n1, n2, m1, m2, m2 - m1, t_stat, p_value, p_value < alpha)


@dataclass
class SRMResult:
    n_control: int
    n_treatment: int
    expected_ratio: float
    chi_square: float
    p_value: float
    srm_detected: bool


def sample_ratio_mismatch(n_control: int, n_treatment: int, expected_ratio: float = 0.5,
                           alpha: float = 0.01) -> SRMResult:
    """Chi-square goodness-of-fit test: is the observed split consistent
    with the intended random assignment ratio? SRM below alpha=0.01 means
    something is broken in assignment/logging and results should not be
    trusted until fixed (standard practice threshold, e.g. Kohavi et al.).
    """
    total = n_control + n_treatment
    if total == 0:
        return SRMResult(0, 0, expected_ratio, 0.0, 1.0, False)
    exp_c = total * expected_ratio
    exp_t = total * (1 - expected_ratio)
    chi2 = ((n_control - exp_c) ** 2) / exp_c + ((n_treatment - exp_t) ** 2) / exp_t
    p_value = _chi2_sf_1df(chi2)
    return SRMResult(n_control, n_treatment, expected_ratio, chi2, p_value, p_value < alpha)


# ---- small self-contained approximations (no scipy dependency) ----

def _norm_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _chi2_sf_1df(x: float) -> float:
    """Survival function of chi-square with 1 df == P(Z^2 > x) == 2*(1-Phi(sqrt(x)))."""
    if x <= 0:
        return 1.0
    return 2 * (1 - _norm_cdf(math.sqrt(x)))
