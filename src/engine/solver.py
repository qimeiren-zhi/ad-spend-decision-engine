"""Step 6: SSOT decision solver assembling the atomic DecisionSnapshot (MATH_SPEC.md v1.7 §5)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional

import numpy as np

from src.schemas.data_contract import EvaluateRequest, RawCanonicalTable, ScenarioKey
from src.schemas.snapshot import (
    ActionCard,
    ActionScenarioForecast,
    AuditTrace,
    CapabilityTier,
    DailyAllocation,
    DecisionSnapshot,
    FeeRatioValue,
    FrictionFlag,
    FxCalibrationMeta,
    GuardrailInfo,
    L0Reason,
    L0SliderReference,
    MasterRegime,
    PromoSource,
    Q1Status,
    Q2Feasibility,
    Q2ReasonCode,
    Q3Actions,
    Q4BlockedReason,
    Q4Pivot,
    Q4TriggerMode,
    ScaleHurdle,
    ScenarioProjection,
    SnapshotMeta,
    StatusQuoProjection,
    VerdictType,
)

from .accounting import (
    AccountingMetrics,
    compute_accounting_metrics,
    compute_budget_state,
    compute_guardrail_domains,
    intersect_intervals,
    intervals_contain,
    solve_master_inequality,
)
from .estimator import (
    BOOTSTRAP_B,
    BOOTSTRAP_SEED,
    DEFAULT_PROMO_MULTIPLIER,
    SCENARIO_KEYS,
    WLS_HALF_LIFE_DAYS,
    EstimatorResult,
    RealInterval,
    _empirical_fee_ratio_quantile,
    estimate,
    evaluate_mbb_schedule_gmv,
    evaluate_mbb_uniform,
    format_fee_ratio,
    max_p_hit_over_intervals,
    solve_mbb_superlevel,
)
from .fx_calibrator import FxCalibrationResult, calibrate_fx
from .preprocess import PreprocessResult, preprocess
from .router import RouterResult, route


@dataclass(slots=True)
class CoreModelFit:
    """Shared SSOT conditional model fit consumed by evaluate() and rolling_backtest.py."""

    capability_tier: CapabilityTier
    is_deterministic_l0: bool
    l0_reason: Optional[L0Reason]
    obs_spend: float
    obs_gmv: float
    obs_plat_roi: Optional[float]
    obs_kappa: Optional[float]
    fx_meta: FxCalibrationMeta
    remaining_dates: list[date]
    psi_rem: np.ndarray
    g0_mid: Optional[float]
    m_mid: Optional[float]
    # Additional internal state reused by evaluate()
    prep: PreprocessResult
    fx: FxCalibrationResult
    routing: RouterResult
    est_res: Optional[EstimatorResult]
    acct: AccountingMetrics
    s_bar_ref: float
    omega: dict[ScenarioKey, tuple[float, float]]
    psi_promo: float
    promo_source: PromoSource
    l0_slider_ref: Optional[L0SliderReference]


def fit_conditional_model(
    table: RawCanonicalTable,
    request: EvaluateRequest,
) -> CoreModelFit:
    """Execute Steps 1–4 + realized Step 5a accounting metrics (SSOT for solver & backtest)."""
    policy = request.policy
    overrides = request.overrides
    tau = request.decision_date

    # Step 1: Causal preprocess & strict future cutoff
    prep = preprocess(
        table,
        tau,
        policy,
        promo_dates_override=(
            overrides.promo_dates_override if overrides is not None else None
        ),
    )

    # Step 2: Strict t <= tau FX calibration & policy currency conversion
    fx = calibrate_fx(prep, policy)

    # Step 3: Windows, scale G_ref & MECE routing
    routing = route(fx.rows, tau)

    # Step 4: Estimation (L1/L2 only; may downgrade to L0 on b1 <= 0)
    est_res: Optional[EstimatorResult] = None
    if routing.tier in ("L1", "L2"):
        est_res = estimate(
            routing,
            fx.rows,
            tau,
            prep.remaining_dates,
            prep.future_promo_map,
            policy,
            overrides,
        )

    is_l0 = (routing.tier == "L0") or (est_res is not None and est_res.downgraded_to_l0)
    capability_tier: CapabilityTier = "L0" if is_l0 else routing.tier
    l0_reason: Optional[L0Reason] = (
        routing.l0_reason
        if routing.tier == "L0"
        else (est_res.l0_reason if (est_res is not None and est_res.downgraded_to_l0) else None)
    )

    # Step 5a: Realized Layer 1 accounting metrics
    acct = compute_accounting_metrics(fx.rows, routing.w_tau, tau, fx.fx_meta.rate_local_per_ad)
    obs_spend = acct.obs_spend
    obs_gmv = acct.obs_gmv

    # Determine scenarios (omega), reference daily spend s_bar_ref, and calendar factors psi_rem
    downgraded_slope = est_res is not None and est_res.downgraded_to_l0
    l0_slider_ref: Optional[L0SliderReference] = None

    if is_l0:
        if overrides.l0_reference_daily_spend is not None:
            s_bar_ref = float(overrides.l0_reference_daily_spend)
        elif downgraded_slope and est_res is not None:
            s_bar_ref = est_res.s_bar_w
        else:
            s_bar_ref = (obs_spend / float(acct.obs_total_days)) if acct.obs_total_days > 0 else 0.0

        if downgraded_slope and est_res is not None:
            l0_slider_ref = L0SliderReference(
                g_bar_w=est_res.g_bar_w,
                s_bar_w=est_res.s_bar_w,
                m_range=(0.0, max(0.0, est_res.m_max)),
            )

        if overrides.l0_manual_scenarios is not None:
            pts = overrides.l0_manual_scenarios
            if len(pts) == 1:
                p0 = (float(pts[0].g0), float(pts[0].m))
                omega: dict[ScenarioKey, tuple[float, float]] = {"lo": p0, "mid": p0, "hi": p0}
            else:
                omega = {
                    "lo": (float(pts[0].g0), float(pts[0].m)),
                    "mid": (float(pts[1].g0), float(pts[1].m)),
                    "hi": (float(pts[2].g0), float(pts[2].m)),
                }
        elif downgraded_slope and est_res is not None:
            p0 = (est_res.g_bar_w, 0.0)
            omega = {"lo": p0, "mid": p0, "hi": p0}
        else:
            if acct.obs_total_days > 0:
                g0_fb = obs_gmv / float(acct.obs_total_days)
            elif routing.w_tau:
                g0_fb = float(np.mean([r.g_c for r in routing.w_tau if r.g_c is not None]))
            else:
                g0_fb = 0.0
            p0 = (max(0.0, g0_fb), 0.0)
            omega = {"lo": p0, "mid": p0, "hi": p0}

        if overrides.promo_multiplier is not None:
            psi_promo = float(overrides.promo_multiplier)
            promo_source: PromoSource = "USER_OVERRIDE"
        else:
            psi_promo = DEFAULT_PROMO_MULTIPLIER
            promo_source = "DEFAULT_CONFIG"

        psi_rem = np.array(
            [psi_promo if prep.future_promo_map.get(d, 0) == 1 else 1.0 for d in prep.remaining_dates],
            dtype=np.float64,
        )
        g0_mid: Optional[float] = None
        m_mid: Optional[float] = None
    else:
        assert est_res is not None
        s_bar_ref = est_res.s_bar_w
        omega = est_res.scenarios
        psi_promo = est_res.psi_promo
        promo_source = est_res.promo_source
        psi_rem = est_res.psi_rem
        g0_mid = float(omega["mid"][0])
        m_mid = float(omega["mid"][1])

    return CoreModelFit(
        capability_tier=capability_tier,
        is_deterministic_l0=is_l0,
        l0_reason=l0_reason,
        obs_spend=obs_spend,
        obs_gmv=obs_gmv,
        obs_plat_roi=acct.obs_plat_roi,
        obs_kappa=acct.obs_kappa,
        fx_meta=fx.fx_meta,
        remaining_dates=prep.remaining_dates,
        psi_rem=psi_rem,
        g0_mid=g0_mid,
        m_mid=m_mid,
        prep=prep,
        fx=fx,
        routing=routing,
        est_res=est_res,
        acct=acct,
        s_bar_ref=s_bar_ref,
        omega=omega,
        psi_promo=psi_promo,
        promo_source=promo_source,
        l0_slider_ref=l0_slider_ref,
    )


def _fee_ratio_sort_key(val: Optional[FeeRatioValue]) -> tuple[int, float]:
    """Order fee ratios cleanly for min/max display: None first, finite ascending, 'INF' last."""
    if val is None:
        return (0, 0.0)
    if val == "INF":
        return (2, 0.0)
    return (1, float(val))


def _pick_gmv_max_l0(
    intervals: list[RealInterval],
    use_midpoint: bool = False,
) -> tuple[float, float, float]:
    """Return (lo, hi, rec) from the widest interval in L0 mode (strictly scale-invariant)."""
    iv = max(intervals, key=lambda x: x.hi - x.lo)
    lo = float(iv.lo)
    hi = float(iv.hi)
    if hi <= lo:
        return lo, hi, lo
    if use_midpoint:
        return lo, hi, float(0.5 * (lo + hi))
    if iv.hi_closed:
        return lo, hi, hi
    rec = hi * (1.0 - 1e-9)
    if rec <= lo:
        rec = 0.5 * (lo + hi)
    return lo, hi, float(rec)


def _pick_gmv_max_l12(
    intervals: list[RealInterval],
    omega_k: tuple[float, float],
    obs_gmv: float,
    obs_spend: float,
    target_fee_ratio: float,
    horizon_h: int,
    m_b: np.ndarray,
    theta: float,
    use_midpoint: bool = False,
) -> tuple[float, float, float]:
    """Return (lo, hi, rec) using Max85 GMV-maximizing rule (strictly scale-invariant).

    When ``use_midpoint=True`` (THROTTLE with ``status_quo_feasible=True``), returns midpoint.
    Otherwise targets ``p_hit >= max(theta, 0.85)`` at the highest feasible spend in the
    widest interval, with 40-step bisection and scale-invariant 1-ULP backoff.
    """
    iv = max(intervals, key=lambda x: x.hi - x.lo)
    lo = float(iv.lo)
    hi = float(iv.hi)
    if hi <= lo:
        return lo, hi, lo
    if use_midpoint:
        return lo, hi, float(0.5 * (lo + hi))

    hi_safe = hi * (1.0 - 1e-9)
    if hi_safe <= lo:
        hi_safe = 0.5 * (lo + hi)

    if iv.lo_closed:
        lo_eval = lo
    else:
        lo_eval = lo + 1e-9 * (hi - lo)
        if lo_eval <= lo or lo_eval >= hi_safe:
            lo_eval = 0.5 * (lo + hi_safe)

    def _p_hit(s_val: float) -> float:
        return evaluate_mbb_uniform(
            s_val, omega_k[0], omega_k[1], obs_gmv, obs_spend, target_fee_ratio, horizon_h, m_b
        ).p_hit

    target_p = max(theta, 0.85)
    p_hi = _p_hit(hi_safe)
    if p_hi >= target_p - 1e-12:
        return lo, hi, float(hi_safe)

    p_lo = _p_hit(lo_eval)
    if p_lo >= target_p - 1e-12:
        a = lo_eval
        b = hi_safe
        for _ in range(40):
            mid = 0.5 * (a + b)
            if _p_hit(mid) >= target_p - 1e-12:
                a = mid
            else:
                b = mid
        return lo, hi, float(a)

    # Entire interval endpoints have p_hit < target_p; pick hi_safe and guard against 1-ULP drop
    if p_hi >= theta - 1e-12:
        return lo, hi, float(hi_safe)

    span = hi - lo
    for alpha in (1e-8, 1e-7, 1e-6, 1e-5, 1e-4, 1e-3, 1e-2):
        cand = max(lo_eval, hi - alpha * span)
        if _p_hit(cand) >= theta - 1e-12:
            return lo, hi, float(cand)

    if p_lo >= theta - 1e-12:
        a = lo_eval
        b = hi_safe
        for _ in range(40):
            mid = 0.5 * (a + b)
            if _p_hit(mid) >= theta - 1e-12:
                a = mid
            else:
                b = mid
        return lo, hi, float(a)

    return lo, hi, float(hi_safe if p_hi >= p_lo else lo_eval)


def _compute_scale_hurdles(
    obs_spend: float,
    obs_gmv: float,
    s_rem_sq: float,
    horizon_h: int,
    target_rho: float,
    guardrail_info: GuardrailInfo,
    fallback_roi_cap: float,
) -> Optional[list[ScaleHurdle]]:
    """Compute required platform ROI hurdles at 1.2x and 1.5x of status-quo pace."""
    if (
        s_rem_sq <= 0.0
        or horizon_h <= 0
        or guardrail_info.high_spend_kappa is None
        or guardrail_info.high_spend_kappa <= 0.0
    ):
        return None
    hk = guardrail_info.high_spend_kappa
    roi_cap_eff = (
        guardrail_info.roi_guard_cap
        if guardrail_info.roi_guard_cap is not None
        else float(fallback_roi_cap)
    )
    hurdles: list[ScaleHurdle] = []
    for mult in (1.2, 1.5):
        rem_spend = float(mult * s_rem_sq)
        daily_spend_avg = float(rem_spend / float(horizon_h))
        g_req = max(0.0, (obs_spend + rem_spend) / target_rho - obs_gmv)
        req_plat_roi = float(g_req / (rem_spend * hk))
        exceeds_roi_cap = bool(req_plat_roi > roi_cap_eff)
        hurdles.append(
            ScaleHurdle(
                pace_multiplier=mult,
                rem_spend=rem_spend,
                daily_spend_avg=daily_spend_avg,
                req_plat_roi=req_plat_roi,
                exceeds_roi_cap=exceeds_roi_cap,
            )
        )
    return hurdles


def _deterministic_fee_ratio(
    s_rem: float,
    g0: float,
    m: float,
    obs_spend: float,
    obs_gmv: float,
    sum_psi_rem: float,
    psi_bar_rem: float,
) -> Optional[FeeRatioValue]:
    g_rem = g0 * sum_psi_rem + m * psi_bar_rem * s_rem
    return format_fee_ratio(obs_spend + s_rem, obs_gmv + g_rem)


def _build_action_card_l12(
    action_type: str,
    feasible: bool,
    rem_lo: Optional[float],
    rem_hi: Optional[float],
    rec: Optional[float],
    horizon_h: int,
    req_plat_roi: Optional[float],
    flags: list[FrictionFlag],
    omega_k: tuple[float, float],
    obs_gmv: float,
    obs_spend: float,
    target_fee_ratio: float,
    m_b: np.ndarray,
    omega_all: dict[ScenarioKey, tuple[float, float]],
    active_scenario: ScenarioKey,
    scale_hurdles: Optional[list[ScaleHurdle]] = None,
) -> ActionCard:
    if not feasible or rec is None:
        return ActionCard(
            action_type=action_type,  # type: ignore[arg-type]
            feasible=False,
            projections_by_scenario=None,
            scale_hurdles=scale_hurdles,
            friction_flags=flags,
        )
    out = evaluate_mbb_uniform(
        rec, omega_k[0], omega_k[1], obs_gmv, obs_spend, target_fee_ratio, horizon_h, m_b
    )
    projections_by_scenario: dict[ScenarioKey, ActionScenarioForecast] = {}
    for k in SCENARIO_KEYS:
        if k == active_scenario:
            out_k = out
        else:
            ok = omega_all[k]
            out_k = evaluate_mbb_uniform(
                rec, ok[0], ok[1], obs_gmv, obs_spend, target_fee_ratio, horizon_h, m_b
            )
        projections_by_scenario[k] = ActionScenarioForecast(
            fee_ratio_p10=out_k.fee_ratio_p10,
            fee_ratio_p50=out_k.fee_ratio_p50,
            fee_ratio_p90=out_k.fee_ratio_p90,
            deterministic_fee_ratio=None,
            p_hit=out_k.p_hit,
        )
    return ActionCard(
        action_type=action_type,  # type: ignore[arg-type]
        feasible=True,
        rem_spend_lo=rem_lo,
        rem_spend_hi=rem_hi,
        recommended_rem_spend=rec,
        daily_spend_avg=rec / float(horizon_h),
        req_plat_roi=req_plat_roi,
        fee_ratio_p10=out.fee_ratio_p10,
        fee_ratio_p50=out.fee_ratio_p50,
        fee_ratio_p90=out.fee_ratio_p90,
        deterministic_fee_ratio=None,
        p_hit=out.p_hit,
        projections_by_scenario=projections_by_scenario,
        friction_flags=flags,
    )


def _build_action_card_l0(
    action_type: str,
    feasible: bool,
    rem_lo: Optional[float],
    rem_hi: Optional[float],
    rec: Optional[float],
    horizon_h: int,
    req_plat_roi: Optional[float],
    flags: list[FrictionFlag],
    omega_k: tuple[float, float],
    obs_gmv: float,
    obs_spend: float,
    sum_psi_rem: float,
    psi_bar_rem: float,
    omega_all: dict[ScenarioKey, tuple[float, float]],
    active_scenario: ScenarioKey,
    scale_hurdles: Optional[list[ScaleHurdle]] = None,
) -> ActionCard:
    if not feasible or rec is None:
        return ActionCard(
            action_type=action_type,  # type: ignore[arg-type]
            feasible=False,
            projections_by_scenario=None,
            scale_hurdles=scale_hurdles,
            friction_flags=flags,
        )
    det_fr = _deterministic_fee_ratio(
        rec, omega_k[0], omega_k[1], obs_spend, obs_gmv, sum_psi_rem, psi_bar_rem
    )
    projections_by_scenario: dict[ScenarioKey, ActionScenarioForecast] = {}
    for k in SCENARIO_KEYS:
        if k == active_scenario:
            det_k = det_fr
        else:
            ok = omega_all[k]
            det_k = _deterministic_fee_ratio(
                rec, ok[0], ok[1], obs_spend, obs_gmv, sum_psi_rem, psi_bar_rem
            )
        projections_by_scenario[k] = ActionScenarioForecast(
            fee_ratio_p10=None,
            fee_ratio_p50=None,
            fee_ratio_p90=None,
            deterministic_fee_ratio=det_k,
            p_hit=None,
        )
    return ActionCard(
        action_type=action_type,  # type: ignore[arg-type]
        feasible=True,
        rem_spend_lo=rem_lo,
        rem_spend_hi=rem_hi,
        recommended_rem_spend=rec,
        daily_spend_avg=rec / float(horizon_h),
        req_plat_roi=req_plat_roi,
        fee_ratio_p10=None,
        fee_ratio_p50=None,
        fee_ratio_p90=None,
        deterministic_fee_ratio=det_fr,
        p_hit=None,
        projections_by_scenario=projections_by_scenario,
        friction_flags=flags,
    )


def evaluate(table: RawCanonicalTable, request: EvaluateRequest) -> DecisionSnapshot:
    """Single source of truth (SSOT) decision engine entry point (6-step acyclic DAG)."""
    policy = request.policy
    tau = request.decision_date

    # Shared SSOT fit (Steps 1–4 + Step 5a)
    fit = fit_conditional_model(table, request)
    prep = fit.prep
    fx = fit.fx
    routing = fit.routing
    est_res = fit.est_res
    acct = fit.acct
    is_l0 = fit.is_deterministic_l0
    capability_tier = fit.capability_tier
    l0_reason = fit.l0_reason
    obs_spend = fit.obs_spend
    obs_gmv = fit.obs_gmv
    s_bar_ref = fit.s_bar_ref
    omega = fit.omega
    psi_promo = fit.psi_promo
    promo_source = fit.promo_source
    psi_rem = fit.psi_rem
    l0_slider_ref = fit.l0_slider_ref
    horizon_h = prep.remaining_days
    target_rho = float(policy.target_fee_ratio)

    s_rem_sq = float(horizon_h) * s_bar_ref
    sum_psi_rem = float(np.sum(psi_rem))
    psi_bar_rem = sum_psi_rem / float(horizon_h)

    # Step 5b: Three-state budget bounds & high-spend guardrail domains
    budget_state = compute_budget_state(fx.policy_values, obs_spend, s_rem_sq)
    search_cap = budget_state.effective_search_cap
    guardrail = compute_guardrail_domains(
        routing.w_tau,
        acct.p_tau,
        s_bar_ref,
        s_rem_sq,
        obs_spend,
        obs_gmv,
        target_rho,
        budget_state,
        policy,
    )

    # Master inequality regimes across all 3 scenarios
    mi_by_k = {
        k: solve_master_inequality(
            obs_spend,
            obs_gmv,
            omega[k][0] * sum_psi_rem,
            omega[k][1] * psi_bar_rem,
            target_rho,
            search_cap,
        )
        for k in SCENARIO_KEYS
    }
    master_regime_by_scenario: dict[ScenarioKey, MasterRegime] = {
        k: mi_by_k[k].regime for k in SCENARIO_KEYS
    }
    delta0_mid = mi_by_k["mid"].delta0

    # Q1 Status Quo Projection
    if is_l0:
        fr_vals = [
            _deterministic_fee_ratio(
                s_rem_sq, omega[k][0], omega[k][1], obs_spend, obs_gmv, sum_psi_rem, psi_bar_rem
            )
            for k in SCENARIO_KEYS
        ]
        fr_sorted = sorted(fr_vals, key=_fee_ratio_sort_key)
        status_quo = StatusQuoProjection(
            rem_spend_plan=s_rem_sq,
            fee_ratio_p10=None,
            fee_ratio_p50=None,
            fee_ratio_p90=None,
            deterministic_fee_ratio_range=(fr_sorted[0], fr_sorted[-1]),
            p_hit=None,
        )
    else:
        assert est_res is not None and est_res.m_b is not None
        sq_out = evaluate_mbb_uniform(
            s_rem_sq,
            omega["mid"][0],
            omega["mid"][1],
            obs_gmv,
            obs_spend,
            target_rho,
            horizon_h,
            est_res.m_b,
        )
        status_quo = StatusQuoProjection(
            rem_spend_plan=s_rem_sq,
            fee_ratio_p10=sq_out.fee_ratio_p10,
            fee_ratio_p50=sq_out.fee_ratio_p50,
            fee_ratio_p90=sq_out.fee_ratio_p90,
            deterministic_fee_ratio_range=None,
            p_hit=sq_out.p_hit,
        )

    q1_status = Q1Status(
        obs_spend=obs_spend,
        obs_gmv=obs_gmv,
        obs_fee_ratio=acct.obs_fee_ratio,
        target_fee_ratio=target_rho,
        paired_coverage_days=acct.paired_coverage_days,
        obs_total_days=acct.obs_total_days,
        obs_plat_roi=acct.obs_plat_roi,
        obs_kappa=acct.obs_kappa,
        recent_subsidy_factor_s=acct.recent_subsidy_factor_s,
        recent_attr_share_a=acct.recent_attr_share_a,
        status_quo=status_quo,
    )

    # Q2 Feasibility
    i_eff: list[RealInterval] = []
    active_scenario: Optional[ScenarioKey] = None
    active_m_zero = False

    if is_l0:
        i_soft = {
            k: intersect_intervals(
                [mi_by_k[k].interval] if mi_by_k[k].interval is not None else [],
                guardrail.c_soft,
            )
            for k in SCENARIO_KEYS
        }
        i_all = {
            k: intersect_intervals(
                [mi_by_k[k].interval] if mi_by_k[k].interval is not None else [],
                guardrail.c_all,
            )
            for k in SCENARIO_KEYS
        }
        common_soft = intersect_intervals(
            intersect_intervals(i_soft["lo"], i_soft["mid"]), i_soft["hi"]
        )
        common_all = intersect_intervals(
            intersect_intervals(i_all["lo"], i_all["mid"]), i_all["hi"]
        )

        if common_soft:
            verdict: VerdictType = "FEASIBLE"
            reason_code: Q2ReasonCode = "L0_COMMON_FEASIBLE"
            l0_common_feasible: Optional[bool] = True
            active_scenario = "mid"
            i_eff = common_all
            active_m_zero = all(omega[k][1] == 0.0 for k in SCENARIO_KEYS)
        elif any(i_all[k] for k in SCENARIO_KEYS):
            verdict = "BORDERLINE"
            reason_code = "L0_PARTIAL_SCENARIO_FEASIBLE"
            l0_common_feasible = False
            if i_all["mid"]:
                active_scenario = "mid"
            else:
                active_scenario = next(k for k in SCENARIO_KEYS if i_all[k])
            i_eff = i_all[active_scenario]
            active_m_zero = omega[active_scenario][1] == 0.0
        else:
            verdict = "INFEASIBLE"
            reason_code = "L0_INFEASIBLE"
            l0_common_feasible = False
            active_scenario = None
            i_eff = []
            active_m_zero = True

        q2_feasibility = Q2Feasibility(
            verdict=verdict,
            active_threshold_theta=None,
            active_scenario=active_scenario,
            p_hit_soft_base=None,
            p_hit_all_by_scenario=None,
            best_p_hit_all=None,
            l0_common_feasible=l0_common_feasible,
            l0_feasible_by_scenario={k: bool(i_all[k]) for k in SCENARIO_KEYS},
            master_regime_by_scenario=master_regime_by_scenario,
            stop_headroom_delta0_mid=delta0_mid,
            guardrail=guardrail.info,
            reason_code=reason_code,
        )
    else:
        assert est_res is not None and est_res.m_b is not None
        m_b = est_res.m_b
        p_hit_soft_base = max_p_hit_over_intervals(
            guardrail.c_soft, omega["mid"][0], omega["mid"][1], obs_gmv, obs_spend, target_rho, horizon_h, m_b
        )
        p_hit_all_by_scenario = {
            k: max_p_hit_over_intervals(
                guardrail.c_all, omega[k][0], omega[k][1], obs_gmv, obs_spend, target_rho, horizon_h, m_b
            )
            for k in SCENARIO_KEYS
        }
        best_p_hit_all = max(p_hit_all_by_scenario.values())

        if p_hit_soft_base >= 0.70:
            verdict = "FEASIBLE"
            theta: Optional[float] = 0.70
            active_scenario = "mid"
            reason_code = "FEASIBLE_WITHIN_SOFT_BUDGET"
        elif best_p_hit_all >= 0.30:
            verdict = "BORDERLINE"
            theta = 0.30
            reason_code = "BORDERLINE_SENSITIVE_OR_APPROVAL_NEEDED"
            if p_hit_all_by_scenario["mid"] >= 0.30:
                active_scenario = "mid"
            else:
                active_scenario = max(SCENARIO_KEYS, key=lambda k: p_hit_all_by_scenario[k])
        else:
            verdict = "INFEASIBLE"
            theta = None
            active_scenario = None
            reason_code = "INFEASIBLE_ALL_SCENARIOS"

        if verdict != "INFEASIBLE" and active_scenario is not None and theta is not None:
            i_eff = solve_mbb_superlevel(
                guardrail.c_all,
                omega[active_scenario][0],
                omega[active_scenario][1],
                obs_gmv,
                obs_spend,
                target_rho,
                horizon_h,
                m_b,
                theta,
            )
            active_m_zero = omega[active_scenario][1] == 0.0

        q2_feasibility = Q2Feasibility(
            verdict=verdict,
            active_threshold_theta=theta,
            active_scenario=active_scenario,
            p_hit_soft_base=p_hit_soft_base,
            p_hit_all_by_scenario=p_hit_all_by_scenario,
            best_p_hit_all=best_p_hit_all,
            l0_common_feasible=None,
            l0_feasible_by_scenario=None,
            master_regime_by_scenario=master_regime_by_scenario,
            stop_headroom_delta0_mid=delta0_mid,
            guardrail=guardrail.info,
            reason_code=reason_code,
        )

    # Q3 Action Cards (STOP, THROTTLE, SCALE)
    scale_hurdles_all = _compute_scale_hurdles(
        obs_spend,
        obs_gmv,
        s_rem_sq,
        horizon_h,
        target_rho,
        guardrail.info,
        float(policy.platform_roi_cap),
    )

    if verdict == "INFEASIBLE" or active_scenario is None:
        status_quo_feasible = False
        actions = [
            ActionCard(action_type="STOP", feasible=False, friction_flags=[]),
            ActionCard(action_type="THROTTLE", feasible=False, friction_flags=[]),
            ActionCard(
                action_type="SCALE",
                feasible=False,
                scale_hurdles=scale_hurdles_all,
                friction_flags=[],
            ),
        ]
    else:
        omega_act = omega[active_scenario]

        def _make_card(
            a_type: str,
            feas: bool,
            r_lo: Optional[float],
            r_hi: Optional[float],
            rec_val: Optional[float],
            req_roi: Optional[float],
            fl: list[FrictionFlag],
            sh: Optional[list[ScaleHurdle]] = None,
        ) -> ActionCard:
            if is_l0:
                return _build_action_card_l0(
                    a_type, feas, r_lo, r_hi, rec_val, horizon_h, req_roi, fl,
                    omega_act, obs_gmv, obs_spend, sum_psi_rem, psi_bar_rem,
                    omega, active_scenario, scale_hurdles=sh,
                )
            assert est_res is not None and est_res.m_b is not None
            return _build_action_card_l12(
                a_type, feas, r_lo, r_hi, rec_val, horizon_h, req_roi, fl,
                omega_act, obs_gmv, obs_spend, target_rho, est_res.m_b,
                omega, active_scenario, scale_hurdles=sh,
            )

        # STATUS QUO feasibility (computed before THROTTLE for v1.7 Max85 vs midpoint rule)
        status_quo_feasible = (s_rem_sq > 0.0) and intervals_contain(i_eff, s_rem_sq)

        # STOP: 0 in I_eff
        stop_feas = intervals_contain(i_eff, 0.0)
        stop_flags: list[FrictionFlag] = (
            ["COLD_START_RISK_GT_5D"] if (stop_feas and horizon_h > 5) else []
        )
        stop_card = _make_card(
            "STOP", stop_feas, 0.0 if stop_feas else None, 0.0 if stop_feas else None,
            0.0 if stop_feas else None, None, stop_flags,
        )

        # THROTTLE: I_eff intersect (0, s_rem_sq)
        throttle_ivs = (
            intersect_intervals(i_eff, [RealInterval(0.0, s_rem_sq, False, False)])
            if s_rem_sq > 0.0
            else []
        )
        if throttle_ivs:
            if is_l0:
                th_lo, th_hi, th_rec = _pick_gmv_max_l0(
                    throttle_ivs, use_midpoint=status_quo_feasible
                )
            else:
                assert est_res is not None and est_res.m_b is not None
                assert theta is not None
                th_lo, th_hi, th_rec = _pick_gmv_max_l12(
                    throttle_ivs,
                    omega_act,
                    obs_gmv,
                    obs_spend,
                    target_rho,
                    horizon_h,
                    est_res.m_b,
                    theta,
                    use_midpoint=status_quo_feasible,
                )
            throttle_card = _make_card(
                "THROTTLE", True, th_lo, th_hi, th_rec, None, ["LOW_SPEND_NO_ROI_GUARDRAIL"]
            )
        else:
            throttle_card = _make_card("THROTTLE", False, None, None, None, None, [])

        # SCALE: gated by m=0 and budget confirmation
        attach_infeas_hurdles = (
            not budget_state.scale_locked_by_unconfirmed_budget or not status_quo_feasible
        )
        infeas_scale_hurdles = scale_hurdles_all if attach_infeas_hurdles else None

        if active_m_zero:
            scale_card = _make_card(
                "SCALE", False, None, None, None, None, ["SCALE_BLOCKED_ZERO_SLOPE"],
                sh=infeas_scale_hurdles,
            )
        elif budget_state.scale_locked_by_unconfirmed_budget:
            scale_card = _make_card(
                "SCALE", False, None, None, None, None, ["SCALE_LOCKED_UNCONFIRMED_BUDGET"],
                sh=infeas_scale_hurdles,
            )
        else:
            scale_ivs = (
                intersect_intervals(i_eff, [RealInterval(s_rem_sq, search_cap, False, True)])
                if search_cap > s_rem_sq
                else []
            )
            if not scale_ivs:
                scale_card = _make_card(
                    "SCALE", False, None, None, None, None, ["EXCEEDS_SEARCH_CAP"],
                    sh=infeas_scale_hurdles,
                )
            else:
                if is_l0:
                    sc_lo, sc_hi, sc_rec = _pick_gmv_max_l0(scale_ivs, use_midpoint=False)
                else:
                    assert est_res is not None and est_res.m_b is not None
                    assert theta is not None
                    sc_lo, sc_hi, sc_rec = _pick_gmv_max_l12(
                        scale_ivs,
                        omega_act,
                        obs_gmv,
                        obs_spend,
                        target_rho,
                        horizon_h,
                        est_res.m_b,
                        theta,
                        use_midpoint=False,
                    )
                g_req = max(0.0, (obs_spend + sc_rec) / target_rho - obs_gmv)
                hk = guardrail.info.high_spend_kappa
                req_plat_roi = (
                    float(g_req / (sc_rec * hk))
                    if (hk is not None and hk > 0.0 and sc_rec > 0.0)
                    else None
                )
                sc_flags: list[FrictionFlag] = []
                soft_tol = 1e-9 * max(1.0, budget_state.remaining_soft_budget)
                if sc_rec > budget_state.remaining_soft_budget + soft_tol:
                    sc_flags.append("EXCEEDS_SOFT_BUDGET_APPROVAL_REQUIRED")
                h_roi = guardrail.info.high_spend_plat_roi
                if h_roi is not None and req_plat_roi is not None and req_plat_roi > 1.20 * h_roi:
                    sc_flags.append("ROI_JUMP_GT_20PCT_RISK")
                scale_card = _make_card(
                    "SCALE", True, sc_lo, sc_hi, sc_rec, req_plat_roi, sc_flags
                )

        actions = [stop_card, throttle_card, scale_card]

    q3_actions = Q3Actions(
        effective_scenario=active_scenario,
        status_quo_feasible=status_quo_feasible,
        actions=actions,
    )

    # Q4 Pivot
    triggered = verdict == "INFEASIBLE"
    trigger_mode: Q4TriggerMode = (
        "AUTO_INFEASIBLE" if triggered else "OPTIONAL_IF_ABANDON_RATIO"
    )
    blocked_reason: Optional[Q4BlockedReason] = None
    projections_by_scenario: Optional[dict[ScenarioKey, ScenarioProjection]] = None
    target_gmv_progress_mid: Optional[float] = None
    daily_allocation_plan: list[DailyAllocation] = []

    if not budget_state.budget_confirmed or search_cap <= 0.0:
        blocked_reason = "BUDGET_UNCONFIRMED_OR_ZERO"
    elif is_l0 and (omega["mid"][1] == 0.0 or all(omega[k][1] == 0.0 for k in SCENARIO_KEYS)):
        blocked_reason = "ZERO_MARGINAL_RETURN"
    else:
        s_push = search_cap * (psi_rem / sum_psi_rem)
        daily_allocation_plan = [
            DailyAllocation(date=d, psi=float(psi_t), spend=float(sp))
            for d, psi_t, sp in zip(prep.remaining_dates, psi_rem, s_push)
        ]

        projections_by_scenario = {}
        if is_l0:
            for k in SCENARIO_KEYS:
                g0_k, m_k = omega[k]
                g_rem_k = float(np.sum(psi_rem * (g0_k + m_k * s_push)))
                g_tot_k = obs_gmv + g_rem_k
                projections_by_scenario[k] = ScenarioProjection(
                    gmv_p10=None,
                    gmv_p50=None,
                    gmv_p90=None,
                    fee_ratio_p50=None,
                    gmv_deterministic=g_tot_k,
                    fee_ratio_deterministic=format_fee_ratio(obs_spend + search_cap, g_tot_k),
                )
            mid_gmv_val = projections_by_scenario["mid"].gmv_deterministic
        else:
            assert (
                est_res is not None
                and est_res.r_tilde_paths is not None
                and est_res.level_mult is not None
            )
            r_paths = est_res.r_tilde_paths
            level_mult = est_res.level_mult
            tot_spend_push = obs_spend + search_cap
            for k in SCENARIO_KEYS:
                g0_k, m_k = omega[k]
                g_hat_t = psi_rem * (g0_k + m_k * s_push)
                g_rem_b = evaluate_mbb_schedule_gmv(g_hat_t, r_paths, level_mult)
                g_tot_b = obs_gmv + g_rem_b
                p10, p50, p90 = np.quantile(g_tot_b, [0.10, 0.50, 0.90])

                pos_mask = g_tot_b > 0.0
                n_inf = int(np.sum(~pos_mask)) if tot_spend_push > 0.0 else 0
                finite_fr = (
                    np.sort(tot_spend_push / g_tot_b[pos_mask])
                    if np.any(pos_mask)
                    else np.empty(0)
                )
                projections_by_scenario[k] = ScenarioProjection(
                    gmv_p10=float(p10),
                    gmv_p50=float(p50),
                    gmv_p90=float(p90),
                    fee_ratio_p50=_empirical_fee_ratio_quantile(finite_fr, n_inf, 0.50),
                    gmv_deterministic=None,
                    fee_ratio_deterministic=None,
                )
            mid_gmv_val = projections_by_scenario["mid"].gmv_p50

        t_gmv_c = fx.policy_values.target_gmv_ref_c
        if t_gmv_c is not None and t_gmv_c > 0.0 and mid_gmv_val is not None:
            target_gmv_progress_mid = float(mid_gmv_val / t_gmv_c)

    q4_pivot = Q4Pivot(
        triggered=triggered,
        trigger_mode=trigger_mode,
        blocked_reason=blocked_reason,
        approved_budget_cap=search_cap,
        primary_scenario="mid",
        projections_by_scenario=projections_by_scenario,
        target_gmv_progress_mid=target_gmv_progress_mid,
        daily_allocation_plan=daily_allocation_plan,
    )

    audit_trace = AuditTrace(
        spec_version="1.7",
        bootstrap_seed=BOOTSTRAP_SEED,
        bootstrap_B=BOOTSTRAP_B,
        block_length_L=(est_res.block_length_L if (not is_l0 and est_res is not None) else None),
        wls_half_life_days=WLS_HALF_LIFE_DAYS,
        mbb_weighting=("DECAY_BLOCK_WEIGHTED_CENTERED" if not is_l0 else None),
        mbb_residual_mean_after_centering=(
            est_res.mbb_residual_mean if (not is_l0 and est_res is not None) else None
        ),
        mbb_n_eff=(est_res.n_eff if (not is_l0 and est_res is not None) else None),
        mbb_n_eff_np=(est_res.n_eff_np if (not is_l0 and est_res is not None) else None),
        mbb_dof_scale=(est_res.dof_scale if (not is_l0 and est_res is not None) else None),
        mbb_hist_level_length=(
            est_res.hist_level_length if (not is_l0 and est_res is not None) else None
        ),
        non_promo_days_used=len(routing.w_np),
        promo_days_used=len(routing.w_p),
        promo_multiplier_used=psi_promo,
        promo_multiplier_source=promo_source,
        wls_slope_raw=(est_res.b1_raw if est_res is not None else None),
        wls_slope_clipped=(
            est_res.b1_clipped if (est_res is not None and not est_res.downgraded_to_l0) else None
        ),
        slope_max_cap=(est_res.m_max if est_res is not None else None),
        scenario_multipliers=(
            est_res.slope_multipliers
            if (est_res is not None and not est_res.downgraded_to_l0)
            else None
        ),
    )

    meta = SnapshotMeta(
        store_alias=policy.store_id,
        decision_date=tau,
        month_total_days=prep.month_total_days,
        remaining_days=horizon_h,
        capability_tier=capability_tier,
        is_deterministic_l0=is_l0,
        l0_reason=l0_reason,
        display_currency=policy.ad_currency,
        local_currency=policy.local_currency,
        fx_calibration=fx.fx_meta,
        budget_state=budget_state,
        l0_slider_reference=l0_slider_ref,
        is_anonymized_demo=False,
    )

    return DecisionSnapshot(
        meta=meta,
        q1_status=q1_status,
        q2_feasibility=q2_feasibility,
        q3_actions=q3_actions,
        q4_pivot=q4_pivot,
        audit_trace=audit_trace,
    )
