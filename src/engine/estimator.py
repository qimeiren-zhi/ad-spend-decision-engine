"""Step 4: L2 local DOW regression, non-promo WLS, slope scenarios, promo factor & two-component MBB.

Strictly aligned with MATH_SPEC.md v1.6 §4.1–§4.3.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Literal, Optional, Union

import numpy as np

from src.schemas.data_contract import ScenarioKey, ScenarioOverrides, StorePolicyConfig
from src.schemas.snapshot import FeeRatioValue, PromoSource

from .fx_calibrator import CalibratedRow
from .router import RouterResult

WLS_HALF_LIFE_DAYS = 14
DEFAULT_PROMO_MULTIPLIER = 1.15
DEFAULT_SLOPE_MULTIPLIERS: dict[ScenarioKey, float] = {"lo": 0.60, "mid": 0.80, "hi": 1.00}
BOOTSTRAP_SEED = 42
BOOTSTRAP_B = 2000
MIN_PROMO_DAYS_FOR_EST = 3

SCENARIO_KEYS: tuple[ScenarioKey, ...] = ("lo", "mid", "hi")


@dataclass(slots=True)
class RealInterval:
    """1D real interval (lo, hi) with explicit closed/open endpoint flags."""

    lo: float
    hi: float
    lo_closed: bool = True
    hi_closed: bool = True

    def is_valid(self) -> bool:
        if self.hi < self.lo:
            return False
        if self.hi == self.lo:
            return self.lo_closed and self.hi_closed
        return True

    def contains(self, x: float, tol: float = 1e-12) -> bool:
        eff_tol = tol * max(abs(x), abs(self.lo), abs(self.hi))
        left_ok = (x >= self.lo - eff_tol) if self.lo_closed else (x > self.lo)
        right_ok = (x <= self.hi + eff_tol) if self.hi_closed else (x < self.hi)
        return left_ok and right_ok


def format_fee_ratio(num: float, den: float) -> Optional[FeeRatioValue]:
    """Safe fee-ratio formatting: None for 0/0, 'INF' for >0/0, else finite float."""
    n = max(0.0, float(num))
    d = max(0.0, float(den))
    if d <= 0.0:
        return None if n <= 0.0 else "INF"
    return float(n / d)


@dataclass(slots=True)
class MbbOutcome:
    """Empirical quantiles & exact hit probability from MBB simulation."""

    fee_ratio_p10: Optional[FeeRatioValue]
    fee_ratio_p50: Optional[FeeRatioValue]
    fee_ratio_p90: Optional[FeeRatioValue]
    p_hit: float


@dataclass(slots=True)
class EstimatorResult:
    """Output of Step 4 (handles both full L1/L2 estimation and b1<=0 L0 downgrade)."""

    downgraded_to_l0: bool
    l0_reason: Optional[Literal["NON_POSITIVE_SLOPE"]]
    psi_dow: dict[int, float]
    s_bar_w: float
    g_bar_w: float
    b1_raw: float
    b1_clipped: Optional[float]
    m_max: float
    g0_fit: Optional[float]
    slope_multipliers: dict[ScenarioKey, float]
    scenarios: dict[ScenarioKey, tuple[float, float]]
    psi_promo: float
    promo_source: PromoSource
    psi_rem: np.ndarray  # shape (H,)
    block_length_L: Optional[int]
    mbb_residual_mean: Optional[float]
    n_eff: Optional[float]
    n_eff_np: Optional[float]
    dof_scale: Optional[float]
    hist_level_length: Optional[int]
    r_tilde_adj: Optional[np.ndarray]  # shape (|W_tau|,)
    level_mult: Optional[np.ndarray]  # shape (B,)
    r_tilde_paths: Optional[np.ndarray]  # shape (B, H)
    m_b: Optional[np.ndarray]  # shape (B,)


def compute_effective_sample_size(weights: np.ndarray) -> float:
    """Kish effective sample size N_eff = (sum w)^2 / sum(w^2), floored at 1.0."""
    w_sum = float(np.sum(weights))
    w_sq_sum = float(np.sum(weights * weights))
    if w_sq_sum <= 0.0:
        return 1.0
    return max(1.0, (w_sum * w_sum) / w_sq_sum)


def compute_dof_scale(n_eff: float, p_dof: int) -> float:
    """Smooth anti-division-by-zero DOF correction factor in [1.0, sqrt(2)] (Safeguard 1)."""
    n_val = max(1.0, float(n_eff))
    denom = max(0.5 * n_val, n_val - float(p_dof))
    return float(math.sqrt(n_val / denom))


def _draw_mbb_paths(
    r_series: np.ndarray,
    block_l: int,
    n_blocks: int,
    block_probs: np.ndarray,
    length: int,
    rng: np.random.Generator,
) -> np.ndarray:
    """Draw BOOTSTRAP_B block-bootstrap residual paths of given length from shared block pool."""
    num_draws = math.ceil(length / block_l)
    sampled_idx = rng.choice(n_blocks, size=(BOOTSTRAP_B, num_draws), replace=True, p=block_probs)
    offsets = np.arange(block_l)
    pos = (sampled_idx[:, :, None] + offsets[None, None, :]).reshape(
        BOOTSTRAP_B, num_draws * block_l
    )[:, :length]
    return r_series[pos]


def evaluate_mbb_schedule_gmv(
    g_hat_t: np.ndarray,
    r_fut: np.ndarray,
    level_mult: np.ndarray,
) -> np.ndarray:
    """Two-component MBB remaining GMV for an arbitrary daily expected-GMV schedule."""
    daily_sum = np.maximum(0.0, (1.0 + r_fut) * g_hat_t[None, :]).sum(axis=1)
    return level_mult * daily_sum


def fit_l2_dow_factors(rows: list[CalibratedRow]) -> dict[int, float]:
    """Fit local-currency log-GMV OLS with month fixed effects & promo control (MATH_SPEC §4.1).

    Returns psi_dow mapping weekday (0=Mon..6=Sun) -> factor with geometric mean == 1.0.
    """
    active = [r for r in rows if r.is_cold_start == 0 and r.g_eff_local > 0.0]
    if not active:
        return {d: 1.0 for d in range(7)}

    months = sorted({(r.date.year, r.date.month) for r in active})
    month_idx = {m: i for i, m in enumerate(months)}
    present_dows = sorted({r.date.weekday() for r in active})
    if len(present_dows) <= 1:
        return {d: 1.0 for d in range(7)}

    ref_dow = 0 if 0 in present_dows else present_dows[0]
    est_dows = [d for d in present_dows if d != ref_dow]
    dow_idx = {d: len(months) + i for i, d in enumerate(est_dows)}

    promos = {r.is_promo for r in active}
    has_promo_col = len(promos) == 2

    n_rows = len(active)
    n_cols = len(months) + len(est_dows) + (1 if has_promo_col else 0)
    x_mat = np.zeros((n_rows, n_cols), dtype=np.float64)
    y_vec = np.empty(n_rows, dtype=np.float64)

    for i, r in enumerate(active):
        x_mat[i, month_idx[(r.date.year, r.date.month)]] = 1.0
        wd = r.date.weekday()
        if wd in dow_idx:
            x_mat[i, dow_idx[wd]] = 1.0
        if has_promo_col and r.is_promo == 1:
            x_mat[i, n_cols - 1] = 1.0
        y_vec[i] = math.log(r.g_eff_local)

    coef, *_ = np.linalg.lstsq(x_mat, y_vec, rcond=None)
    beta = {d: 0.0 for d in range(7)}
    for d in est_dows:
        beta[d] = float(coef[dow_idx[d]])

    mean_beta = sum(beta.values()) / 7.0
    return {d: float(math.exp(beta[d] - mean_beta)) for d in range(7)}


def estimate(
    router_res: RouterResult,
    all_rows: list[CalibratedRow],
    decision_date: date,
    remaining_dates: list[date],
    future_promo_map: dict[date, Literal[0, 1]],
    policy: StorePolicyConfig,
    overrides: ScenarioOverrides,
) -> EstimatorResult:
    """Execute Step 4 for L1/L2 tiers."""
    psi_dow = (
        fit_l2_dow_factors(all_rows)
        if router_res.tier == "L2"
        else {d: 1.0 for d in range(7)}
    )

    g_ref = router_res.g_ref
    w_np = router_res.w_np
    w_tau = router_res.w_tau
    w_p = router_res.w_p

    # Non-promo WLS in dimensionless space
    days_ago_np = np.array([(decision_date - r.date).days for r in w_np], dtype=np.float64)
    weights_np = np.power(2.0, -days_ago_np / float(WLS_HALF_LIFE_DAYS))
    s_tilde = np.array([r.s_c / g_ref for r in w_np], dtype=np.float64)
    g_dow_tilde = np.array(
        [(r.g_c / psi_dow[r.date.weekday()]) / g_ref for r in w_np],
        dtype=np.float64,
    )

    w_sum = float(np.sum(weights_np))
    s_bar_tilde = float(np.sum(weights_np * s_tilde) / w_sum)
    g_bar_tilde = float(np.sum(weights_np * g_dow_tilde) / w_sum)
    ds = s_tilde - s_bar_tilde
    dg = g_dow_tilde - g_bar_tilde
    denom_wls = float(np.sum(weights_np * ds * ds))
    b1_raw = float(np.sum(weights_np * ds * dg) / denom_wls) if denom_wls > 1e-18 else 0.0

    s_bar_w = s_bar_tilde * g_ref
    g_bar_w = g_bar_tilde * g_ref

    # Recent subsidy factor s_recent (ratio of sums over GR > 0 in W_tau, fallback 1.0)
    gr_rows = [r for r in w_tau if r.gr_c is not None and r.gr_c > 0.0]
    if gr_rows:
        sum_gr = sum(r.gr_c for r in gr_rows if r.gr_c is not None)
        sum_g = sum(r.g_c for r in gr_rows if r.g_c is not None)
        s_recent = float(sum_g / sum_gr) if sum_gr > 0.0 else 1.0
    else:
        s_recent = 1.0

    m_max = (
        min(float(policy.platform_roi_cap) * s_recent, g_bar_tilde / s_bar_tilde)
        if s_bar_tilde > 0.0
        else 0.0
    )

    slope_mults: dict[ScenarioKey, float] = (
        dict(overrides.slope_multipliers)
        if overrides.slope_multipliers is not None
        else dict(DEFAULT_SLOPE_MULTIPLIERS)
    )

    # Downgrade to L0 if slope is non-positive or unidentifiable
    if b1_raw <= 0.0 or s_bar_w <= 0.0 or m_max <= 0.0:
        psi_promo_fb = (
            float(overrides.promo_multiplier)
            if overrides.promo_multiplier is not None
            else DEFAULT_PROMO_MULTIPLIER
        )
        promo_src_fb: PromoSource = (
            "USER_OVERRIDE" if overrides.promo_multiplier is not None else "DEFAULT_CONFIG"
        )
        psi_rem_fb = np.array(
            [psi_promo_fb if future_promo_map.get(d, 0) == 1 else 1.0 for d in remaining_dates],
            dtype=np.float64,
        )
        return EstimatorResult(
            downgraded_to_l0=True,
            l0_reason="NON_POSITIVE_SLOPE",
            psi_dow={d: 1.0 for d in range(7)},
            s_bar_w=max(0.0, s_bar_w),
            g_bar_w=max(0.0, g_bar_w),
            b1_raw=b1_raw,
            b1_clipped=None,
            m_max=max(0.0, m_max),
            g0_fit=None,
            slope_multipliers=slope_mults,
            scenarios={k: (max(0.0, g_bar_w), 0.0) for k in SCENARIO_KEYS},
            psi_promo=psi_promo_fb,
            promo_source=promo_src_fb,
            psi_rem=psi_rem_fb,
            block_length_L=None,
            mbb_residual_mean=None,
            n_eff=None,
            n_eff_np=None,
            dof_scale=None,
            hist_level_length=None,
            r_tilde_adj=None,
            level_mult=None,
            r_tilde_paths=None,
            m_b=None,
        )

    b1_clipped = min(b1_raw, m_max)
    g0_fit_tilde = max(0.0, g_bar_tilde - b1_clipped * s_bar_tilde)
    g0_fit = g0_fit_tilde * g_ref

    scenarios: dict[ScenarioKey, tuple[float, float]] = {}
    for k in SCENARIO_KEYS:
        m_k = slope_mults[k] * b1_clipped
        g0_k_tilde = max(0.0, g_bar_tilde - m_k * s_bar_tilde)
        scenarios[k] = (g0_k_tilde * g_ref, m_k)

    # Local-in-time spend-controlled promo multiplier psi_promo
    # (reuses WLS_HALF_LIFE_DAYS=14; multiplicative identity floor max(1.0, ratio))
    if overrides.promo_multiplier is not None:
        psi_promo = float(overrides.promo_multiplier)
        promo_source: PromoSource = "USER_OVERRIDE"
    elif len(w_p) >= MIN_PROMO_DAYS_FOR_EST:
        half_life_f = float(WLS_HALF_LIFE_DAYS)
        g_np_tilde = np.array(
            [(rn.g_c / g_ref) / psi_dow[rn.date.weekday()] for rn in w_np],
            dtype=np.float64,
        )
        s_np_tilde = np.array([rn.s_c / g_ref for rn in w_np], dtype=np.float64)
        num = 0.0
        den = 0.0
        for rp in w_p:
            # Causal symmetric local kernel over W_tau^np centered at rp.date
            d_loc = np.array(
                [abs((rp.date - rn.date).days) for rn in w_np], dtype=np.float64
            )
            k_loc = np.power(2.0, -d_loc / half_life_f)
            k_sum = float(np.sum(k_loc))
            if k_sum <= 0.0:
                continue
            g_bar_loc = float(np.sum(k_loc * g_np_tilde) / k_sum)
            s_bar_loc = float(np.sum(k_loc * s_np_tilde) / k_sum)
            s_diff_loc = s_np_tilde - s_bar_loc
            var_s_loc = float(np.sum(k_loc * s_diff_loc * s_diff_loc))
            if var_s_loc > 1e-12:
                cov_loc = float(np.sum(k_loc * s_diff_loc * (g_np_tilde - g_bar_loc)))
                b1_loc = cov_loc / var_s_loc
            else:
                b1_loc = 0.0
            b1_loc_clip = max(0.0, min(b1_loc, m_max))
            g0_loc_tilde = max(0.0, g_bar_loc - b1_loc_clip * s_bar_loc)

            w_rec = 2.0 ** (-float((decision_date - rp.date).days) / half_life_f)
            dow_p = psi_dow[rp.date.weekday()]
            num += w_rec * (rp.g_c / g_ref)
            den += w_rec * dow_p * (g0_loc_tilde + b1_loc_clip * (rp.s_c / g_ref))
        if num > 0.0 and den > 0.0:
            psi_promo = max(1.0, float(num / den))
            promo_source = "SPEND_CONTROLLED_WLS"
        else:
            psi_promo = DEFAULT_PROMO_MULTIPLIER
            promo_source = "DEFAULT_CONFIG"
    else:
        psi_promo = DEFAULT_PROMO_MULTIPLIER
        promo_source = "DEFAULT_CONFIG"

    # Two-component Weighted Centered MBB on W_tau (MATH_SPEC.md v1.6 §4.3)
    n_w = len(w_tau)
    psi_w = np.array(
        [
            psi_dow[r.date.weekday()] * (psi_promo if r.is_promo == 1 else 1.0)
            for r in w_tau
        ],
        dtype=np.float64,
    )
    g_w_tilde = np.array([r.g_c / g_ref for r in w_tau], dtype=np.float64)
    s_w_tilde = np.array([r.s_c / g_ref for r in w_tau], dtype=np.float64)
    g_hat_fit_tilde = psi_w * (g0_fit_tilde + b1_clipped * s_w_tilde)
    r_denom = np.maximum(g_hat_fit_tilde, 0.1)
    r_raw = (g_w_tilde - g_hat_fit_tilde) / r_denom

    days_ago_w = np.array([(decision_date - r.date).days for r in w_tau], dtype=np.float64)
    w_all = np.power(2.0, -days_ago_w / float(WLS_HALF_LIFE_DAYS))

    block_l = min(n_w, max(2, int(math.floor(n_w ** (1.0 / 3.0) + 1e-12))))
    n_blocks = n_w - block_l + 1

    block_w = np.array([np.mean(w_all[j : j + block_l]) for j in range(n_blocks)], dtype=np.float64)
    block_probs = block_w / float(np.sum(block_w))
    block_r_means = np.array(
        [np.mean(r_raw[j : j + block_l]) for j in range(n_blocks)], dtype=np.float64
    )
    r_bar_mbb = float(np.sum(block_probs * block_r_means))
    r_tilde = r_raw - r_bar_mbb

    # Safeguard 1: Kish effective sample sizes & smooth DOF correction in [1.0, sqrt(2)]
    n_eff = compute_effective_sample_size(w_all)
    n_eff_np = compute_effective_sample_size(weights_np)
    p_dof = 3 if promo_source == "SPEND_CONTROLLED_WLS" else 2
    dof_scale = compute_dof_scale(n_eff, p_dof)
    r_tilde_adj = dof_scale * r_tilde

    centered_block_means = np.array(
        [np.mean(r_tilde_adj[j : j + block_l]) for j in range(n_blocks)], dtype=np.float64
    )
    mbb_residual_mean = float(np.sum(block_probs * centered_block_means))

    # Safeguard 2: half-up rounding, independent block-draw reuse & multiplicative composition
    hist_level_length = max(1, int(math.floor(n_eff_np + 0.5)))
    horizon_h = len(remaining_dates)
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    r_tilde_paths = _draw_mbb_paths(r_tilde_adj, block_l, n_blocks, block_probs, horizon_h, rng)
    r_hist = _draw_mbb_paths(r_tilde_adj, block_l, n_blocks, block_probs, hist_level_length, rng)
    delta_level = np.mean(r_hist, axis=1)  # (B,)
    level_mult = np.maximum(0.0, 1.0 + delta_level)  # (B,)

    psi_rem = np.array(
        [
            psi_dow[d.weekday()] * (psi_promo if future_promo_map.get(d, 0) == 1 else 1.0)
            for d in remaining_dates
        ],
        dtype=np.float64,
    )
    m_b = level_mult * (np.maximum(0.0, 1.0 + r_tilde_paths) @ psi_rem)  # (B,)

    return EstimatorResult(
        downgraded_to_l0=False,
        l0_reason=None,
        psi_dow=psi_dow,
        s_bar_w=s_bar_w,
        g_bar_w=g_bar_w,
        b1_raw=b1_raw,
        b1_clipped=b1_clipped,
        m_max=m_max,
        g0_fit=g0_fit,
        slope_multipliers=slope_mults,
        scenarios=scenarios,
        psi_promo=psi_promo,
        promo_source=promo_source,
        psi_rem=psi_rem,
        block_length_L=block_l,
        mbb_residual_mean=mbb_residual_mean,
        n_eff=n_eff,
        n_eff_np=n_eff_np,
        dof_scale=dof_scale,
        hist_level_length=hist_level_length,
        r_tilde_adj=r_tilde_adj,
        level_mult=level_mult,
        r_tilde_paths=r_tilde_paths,
        m_b=m_b,
    )


def _empirical_fee_ratio_quantile(
    finite_vals: np.ndarray,
    n_inf: int,
    q: float,
) -> Optional[FeeRatioValue]:
    """Compute empirical quantile q over defined fee-ratio samples (finite + '+inf')."""
    n_fin = len(finite_vals)
    n_tot = n_fin + n_inf
    if n_tot == 0:
        return None
    if n_tot == 1:
        return "INF" if n_inf == 1 else float(finite_vals[0])

    idx = q * (n_tot - 1)
    lo_i = int(math.floor(idx))
    hi_i = int(math.ceil(idx))
    frac = idx - lo_i

    if lo_i >= n_fin or (hi_i >= n_fin and frac > 0.0):
        return "INF"
    lo_val = float(finite_vals[lo_i])
    hi_val = float(finite_vals[hi_i])
    return float(lo_val + frac * (hi_val - lo_val))


def evaluate_mbb_uniform(
    s_rem: float,
    g0: float,
    m: float,
    obs_gmv: float,
    obs_spend: float,
    target_fee_ratio: float,
    horizon_h: int,
    m_b: np.ndarray,
) -> MbbOutcome:
    """Evaluate exact MBB quantiles & hit probability at uniform remaining spend s_rem."""
    g_rem_b = (g0 + m * (s_rem / float(horizon_h))) * m_b
    g_tot_b = obs_gmv + g_rem_b
    s_tot = obs_spend + s_rem

    hits = (g_tot_b > 0.0) & (target_fee_ratio * g_tot_b >= s_tot)
    p_hit = float(np.mean(hits))

    pos_mask = g_tot_b > 0.0
    zero_mask = ~pos_mask
    n_inf = int(np.sum(zero_mask)) if s_tot > 0.0 else 0
    finite_vals = np.sort(s_tot / g_tot_b[pos_mask]) if np.any(pos_mask) else np.empty(0)

    return MbbOutcome(
        fee_ratio_p10=_empirical_fee_ratio_quantile(finite_vals, n_inf, 0.10),
        fee_ratio_p50=_empirical_fee_ratio_quantile(finite_vals, n_inf, 0.50),
        fee_ratio_p90=_empirical_fee_ratio_quantile(finite_vals, n_inf, 0.90),
        p_hit=p_hit,
    )


def _draw_hit_intervals(
    intervals: list[RealInterval],
    g0: float,
    m: float,
    obs_gmv: float,
    obs_spend: float,
    target_fee_ratio: float,
    horizon_h: int,
    m_b: np.ndarray,
) -> tuple[list[tuple[float, float, bool, bool]], float]:
    """Compute exact normalized hit intervals for each MBB draw restricted to `intervals`.

    Returns (list of (lo_norm, hi_norm, lo_closed, hi_closed), scale).
    Working in normalized coordinates guarantees scale invariance under c > 0.
    """
    valid_ivs = [iv for iv in intervals if iv.is_valid()]
    if not valid_ivs:
        return [], 1.0

    max_iv = max(iv.hi for iv in valid_ivs)
    scale = max(max_iv, obs_gmv, obs_spend, g0)
    if scale <= 0.0:
        scale = 1.0

    g0_n = g0 / scale
    obs_gmv_n = obs_gmv / scale
    obs_spend_n = obs_spend / scale

    a_b = 1.0 - target_fee_ratio * (m / float(horizon_h)) * m_b
    c_b = target_fee_ratio * (obs_gmv_n + g0_n * m_b) - obs_spend_n

    # Zero-denominator positivity check: obs_gmv + (g0 + m * S / H) * M_b > 0
    always_pos = obs_gmv_n > 0.0
    pos_at_zero = always_pos | ((g0_n * m_b) > 0.0)
    never_pos = (~pos_at_zero) & ((m * m_b) <= 0.0)
    need_open_zero = (~pos_at_zero) & (~never_pos)

    out: list[tuple[float, float, bool, bool]] = []
    n_b = len(m_b)
    norm_ivs = [(iv.lo / scale, iv.hi / scale, iv.lo_closed, iv.hi_closed) for iv in valid_ivs]

    for iv_lo, iv_hi, iv_lo_c, iv_hi_c in norm_ivs:
        for b in range(n_b):
            if never_pos[b]:
                continue
            ab = float(a_b[b])
            cb = float(c_b[b])

            lo = iv_lo
            hi = iv_hi
            lo_c = iv_lo_c
            hi_c = iv_hi_c

            if need_open_zero[b] and lo <= 0.0:
                lo = 0.0
                lo_c = False

            if ab > 0.0:
                bound = cb / ab
                if bound < hi:
                    hi = bound
                    hi_c = True
                elif bound == hi:
                    hi_c = hi_c and True
            elif ab == 0.0:
                if cb < 0.0:
                    continue
            else:  # ab < 0.0
                bound = cb / ab
                if bound > lo:
                    lo = bound
                    lo_c = False if (need_open_zero[b] and bound <= 0.0) else True

            if hi < lo:
                continue
            if hi == lo and not (lo_c and hi_c):
                continue
            out.append((lo, hi, lo_c, hi_c))

    return out, scale


def _sweep_counts(
    hit_ivs: list[tuple[float, float, bool, bool]],
) -> tuple[list[float], list[int], list[int]]:
    """Exact 1D event sweep over normalized intervals (handles closed & open endpoints exactly).

    Returns:
      coords: strictly increasing unique coordinates x_0 < x_1 < ... < x_{k-1}
      pt_counts: hit count at each exact point x_i
      seg_counts: hit count on each open segment (x_i, x_{i+1}) (length k - 1)
    """
    if not hit_ivs:
        return [], [], []

    raw_coords: list[float] = []
    for lo, hi, _, _ in hit_ivs:
        raw_coords.append(lo)
        raw_coords.append(hi)
    raw_coords.sort()

    # Cluster coordinates within tiny relative tolerance without merging 0.0 with positive values
    tol = 1e-13
    coords: list[float] = [raw_coords[0]]
    for x in raw_coords[1:]:
        prev = coords[-1]
        if (x == 0.0 and prev == 0.0) or (x != 0.0 and prev != 0.0 and abs(x - prev) <= tol * max(1.0, abs(x))):
            continue
        coords.append(x)

    def _find_idx(val: float) -> int:
        # Binary search for closest coordinate index
        lo_i = 0
        hi_i = len(coords) - 1
        while lo_i < hi_i:
            mid_i = (lo_i + hi_i) // 2
            if coords[mid_i] < val:
                lo_i = mid_i + 1
            else:
                hi_i = mid_i
        best = lo_i
        if best > 0 and abs(coords[best - 1] - val) < abs(coords[best] - val):
            best = best - 1
        return best

    m = len(coords)
    start_closed = [0] * m
    start_open = [0] * m
    end_closed = [0] * m
    end_open = [0] * m

    for lo, hi, lo_c, hi_c in hit_ivs:
        i_lo = _find_idx(lo)
        i_hi = _find_idx(hi)
        if lo_c:
            start_closed[i_lo] += 1
        else:
            start_open[i_lo] += 1
        if hi_c:
            end_closed[i_hi] += 1
        else:
            end_open[i_hi] += 1

    pt_counts = [0] * m
    seg_counts = [0] * max(0, m - 1)
    active = 0
    for i in range(m):
        # Enter closed lower bounds at x_i before evaluating point x_i
        pt_counts[i] = active + start_closed[i] - end_open[i]
        if i + 1 < m:
            active = active + start_closed[i] + start_open[i] - end_closed[i] - end_open[i]
            seg_counts[i] = active

    return coords, pt_counts, seg_counts


def max_p_hit_over_intervals(
    intervals: list[RealInterval],
    g0: float,
    m: float,
    obs_gmv: float,
    obs_spend: float,
    target_fee_ratio: float,
    horizon_h: int,
    m_b: np.ndarray,
) -> float:
    """Exact global max_{S in intervals} P_hit(S) via 1D event sweep."""
    hit_ivs, _ = _draw_hit_intervals(
        intervals, g0, m, obs_gmv, obs_spend, target_fee_ratio, horizon_h, m_b
    )
    if not hit_ivs:
        return 0.0
    _, pt_counts, seg_counts = _sweep_counts(hit_ivs)
    best = max(pt_counts)
    if seg_counts:
        best = max(best, max(seg_counts))
    return float(best) / float(len(m_b))


def solve_mbb_superlevel(
    intervals: list[RealInterval],
    g0: float,
    m: float,
    obs_gmv: float,
    obs_spend: float,
    target_fee_ratio: float,
    horizon_h: int,
    m_b: np.ndarray,
    theta: float,
) -> list[RealInterval]:
    """Exact superlevel set {S in intervals | P_hit(S) >= theta} via 1D event sweep."""
    n_b = len(m_b)
    min_hits = int(math.ceil(theta * n_b - 1e-12))

    hit_ivs, scale = _draw_hit_intervals(
        intervals, g0, m, obs_gmv, obs_spend, target_fee_ratio, horizon_h, m_b
    )
    if not hit_ivs:
        return []

    coords, pt_counts, seg_counts = _sweep_counts(hit_ivs)
    m = len(coords)

    raw_pieces: list[RealInterval] = []
    for i in range(m):
        if pt_counts[i] >= min_hits:
            raw_pieces.append(RealInterval(coords[i], coords[i], True, True))
        if i + 1 < m and seg_counts[i] >= min_hits:
            raw_pieces.append(RealInterval(coords[i], coords[i + 1], False, False))

    if not raw_pieces:
        return []

    # Merge contiguous/touching pieces
    merged: list[RealInterval] = [raw_pieces[0]]
    for piece in raw_pieces[1:]:
        last = merged[-1]
        if piece.lo <= last.hi and (piece.lo < last.hi or last.hi_closed or piece.lo_closed):
            new_hi = max(last.hi, piece.hi)
            if piece.hi > last.hi:
                new_hi_c = piece.hi_closed
            elif piece.hi == last.hi:
                new_hi_c = last.hi_closed or piece.hi_closed
            else:
                new_hi_c = last.hi_closed
            merged[-1] = RealInterval(last.lo, new_hi, last.lo_closed, new_hi_c)
        else:
            merged.append(piece)

    return [
        RealInterval(iv.lo * scale, iv.hi * scale, iv.lo_closed, iv.hi_closed)
        for iv in merged
    ]
