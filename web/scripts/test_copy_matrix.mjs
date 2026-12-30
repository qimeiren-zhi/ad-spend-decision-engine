import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const WEB_ROOT = path.resolve(__dirname, "..");

// 1. Compile pure-logic insightCopy.ts into a disposable temp dir (leaves web/dist/ untouched).
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "roi-copy-matrix-"));
let passed = 0;

function test(name, fn) {
  fn();
  passed += 1;
}

function flattenKeys(obj, prefix = "") {
  const out = {};
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (v !== null && typeof v === "object" && !Array.isArray(v)) {
      Object.assign(out, flattenKeys(v, key));
    } else {
      out[key] = v;
    }
  }
  return out;
}

function render(flatLocale, key, params = {}) {
  const tpl = flatLocale[key];
  assert.equal(typeof tpl, "string", `Missing locale key: ${key}`);
  return tpl.replace(/\{\{(\w+)\}\}/g, (_, p) => {
    const val = params[p];
    assert.ok(val !== undefined && val !== null, `Missing param {{${p}}} for key ${key}`);
    return String(val);
  });
}

function assertCleanRendered(str, label) {
  assert.ok(!str.includes("undefined"), `[${label}] contains 'undefined': ${str}`);
  assert.ok(!str.includes("NaN"), `[${label}] contains 'NaN': ${str}`);
  assert.ok(!str.includes("{{"), `[${label}] contains unreplaced placeholder: ${str}`);
}

function makeAction(action_type, overrides = {}) {
  return {
    action_type,
    feasible: false,
    rem_spend_lo: null,
    rem_spend_hi: null,
    recommended_rem_spend: null,
    daily_spend_avg: null,
    req_plat_roi: null,
    fee_ratio_p10: null,
    fee_ratio_p50: null,
    fee_ratio_p90: null,
    deterministic_fee_ratio: null,
    p_hit: null,
    projections_by_scenario: null,
    scale_hurdles: null,
    friction_flags: [],
    ...overrides,
  };
}

function makeSnapshot({
  tier = "L2",
  isL0 = false,
  verdict = "FEASIBLE",
  reasonCode = "FEASIBLE_WITHIN_SOFT_BUDGET",
  sqOk = true,
  obsFee = 0.085,
  targetFee = 0.1,
  sqPHit = 0.92,
  bestPHit = 0.92,
  probs = { lo: 0.92, mid: 0.96, hi: 0.99 },
  activeScenario = "lo",
  scaleLocked = false,
  l0Common = null,
  l0ByScenario = null,
  remainingDays = 10,
  actions = null,
} = {}) {
  const defaultActions = actions ?? [
    makeAction("STOP", { feasible: true, rem_spend_lo: 0, rem_spend_hi: 0, recommended_rem_spend: 0, daily_spend_avg: 0, fee_ratio_p50: 0.04, p_hit: 1.0 }),
    makeAction("THROTTLE", { feasible: true, rem_spend_lo: 0, rem_spend_hi: 1200, recommended_rem_spend: 1200, daily_spend_avg: 120, fee_ratio_p50: 0.082, p_hit: 0.85 }),
    makeAction("SCALE", { feasible: false }),
  ];

  return {
    meta: {
      store_alias: "Test_Store",
      decision_date: "2025-12-21",
      month_total_days: 31,
      remaining_days: remainingDays,
      capability_tier: tier,
      is_deterministic_l0: isL0,
      l0_reason: isL0 ? "INSUFFICIENT_NON_PROMO_DAYS" : null,
      display_currency: "USD",
      local_currency: "VND",
      fx_calibration: {
        rate_local_per_ad: 26000,
        method: "ROBUST_MEDIAN_NATIVE",
        valid_days_used: 10,
        fallback_warning: false,
      },
      budget_state: {
        monthly_budget_quota: null,
        remaining_soft_budget: 2000,
        effective_search_cap: 2000,
        budget_confirmed: !scaleLocked,
        scale_locked_by_unconfirmed_budget: scaleLocked,
      },
      l0_slider_reference: null,
      is_anonymized_demo: true,
    },
    q1_status: {
      obs_spend: 1000,
      obs_gmv: obsFee > 0 ? 1000 / obsFee : 0,
      obs_fee_ratio: obsFee,
      target_fee_ratio: targetFee,
      paired_coverage_days: 20,
      obs_total_days: 21,
      obs_plat_roi: 11.2,
      obs_kappa: 0.95,
      recent_subsidy_factor_s: 0.92,
      recent_attr_share_a: 0.97,
      status_quo: {
        rem_spend_plan: 1100,
        fee_ratio_p10: 0.075,
        fee_ratio_p50: 0.086,
        fee_ratio_p90: 0.098,
        deterministic_fee_ratio_range: isL0 ? [0.095, 0.135] : null,
        p_hit: isL0 ? null : sqPHit,
      },
    },
    q2_feasibility: {
      verdict,
      active_threshold_theta: isL0 ? null : 0.7,
      active_scenario: isL0 ? null : activeScenario,
      p_hit_soft_base: isL0 ? null : sqPHit,
      p_hit_all_by_scenario: isL0 ? null : probs,
      best_p_hit_all: isL0 ? null : bestPHit,
      l0_common_feasible: l0Common,
      l0_feasible_by_scenario: l0ByScenario,
      master_regime_by_scenario: { lo: "A", mid: "A", hi: "A" },
      stop_headroom_delta0_mid: 0.05,
      guardrail: { high_spend_kappa: 0.95, high_spend_plat_roi: 11.0, roi_guard_cap: 15.0 },
      reason_code: reasonCode,
    },
    q3_actions: {
      effective_scenario: isL0 ? null : activeScenario,
      status_quo_feasible: sqOk,
      actions: defaultActions,
    },
    q4_pivot: {
      triggered: verdict === "INFEASIBLE",
      trigger_mode: verdict === "INFEASIBLE" ? "AUTO_INFEASIBLE" : "NOT_TRIGGERED",
      blocked_reason: "BUDGET_UNCONFIRMED_OR_ZERO",
      approved_budget_cap: 0,
      primary_scenario: "mid",
      projections_by_scenario: null,
      target_gmv_progress_mid: null,
      daily_allocation_plan: [],
    },
    audit_trace: {
      spec_version: "1.7",
      bootstrap_seed: 42,
      bootstrap_B: 500,
      block_length_L: 3,
      wls_half_life_days: 7,
      mbb_weighting: "DECAY_BLOCK_WEIGHTED_CENTERED",
      mbb_residual_mean_after_centering: 0,
      mbb_n_eff: 12,
      mbb_n_eff_np: 10,
      mbb_dof_scale: 1.05,
      mbb_hist_level_length: 21,
      non_promo_days_used: 18,
      promo_days_used: 3,
      promo_multiplier_used: 1.5,
      promo_multiplier_source: "SPEND_CONTROLLED_WLS",
      wls_slope_raw: 4.5,
      wls_slope_clipped: 4.5,
      slope_max_cap: 10.0,
      scenario_multipliers: { lo: 0.8, mid: 1.0, hi: 1.2 },
    },
  };
}

function makeClosed({ achieved, obsFeeRatio, obsSpend = 2000, target = 0.1 }) {
  return {
    store_alias: "Test_Store",
    decision_date: "2025-12-31",
    month_total_days: 31,
    display_currency: "USD",
    local_currency: "VND",
    obs_spend: obsSpend,
    obs_gmv: obsFeeRatio === "INF" || obsFeeRatio === null ? 0 : obsSpend / obsFeeRatio,
    obs_fee_ratio: obsFeeRatio,
    target_fee_ratio: target,
    achieved,
    fee_ratio_gap_pp:
      typeof obsFeeRatio === "number" ? (obsFeeRatio - target) * 100 : null,
    daily_spend_avg: obsSpend / 31,
    monthly_budget_quota: null,
    target_gmv_ref: null,
    target_gmv_progress: null,
    paired_coverage_days: 31,
    obs_total_days: 31,
    obs_plat_roi: obsFeeRatio === "INF" || obsFeeRatio === null ? null : 10,
    obs_kappa: obsFeeRatio === "INF" || obsFeeRatio === null ? null : 1,
    recent_subsidy_factor_s: 1,
    recent_attr_share_a: 1,
    fx_calibration: {
      rate_local_per_ad: 26000,
      method: "ROBUST_MEDIAN_NATIVE",
      valid_days_used: 31,
      fallback_warning: false,
    },
  };
}

try {
  const tscBin = path.join(WEB_ROOT, "node_modules", "typescript", "bin", "tsc");
  const entryTs = path.join(WEB_ROOT, "src", "utils", "insightCopy.ts");
  const promoTs = path.join(WEB_ROOT, "src", "utils", "promoCalendar.ts");
  execFileSync(
    process.execPath,
    [
      tscBin,
      entryTs,
      promoTs,
      "--outDir",
      tmpDir,
      "--module",
      "ESNext",
      "--target",
      "ES2020",
      "--moduleResolution",
      "bundler",
      "--skipLibCheck",
    ],
    { stdio: "inherit" },
  );

  const compiledJs = path.join(tmpDir, "utils", "insightCopy.js");
  const modPath = fs.existsSync(compiledJs)
    ? compiledJs
    : path.join(tmpDir, "insightCopy.js");
  const compiledPromoJs = path.join(tmpDir, "utils", "promoCalendar.js");
  const promoModPath = fs.existsSync(compiledPromoJs)
    ? compiledPromoJs
    : path.join(tmpDir, "promoCalendar.js");
  // Emit minimal package.json so Node treats temp dir as ESM
  fs.writeFileSync(path.join(tmpDir, "package.json"), JSON.stringify({ type: "module" }));
  const {
    resolveInsightPage1State,
    resolveInsightPage2State,
    resolveCard5PivotTier,
    resolveScaleDetailMode,
    pickPreferredAction,
    resolveNextSelectedAction,
  } = await import(pathToFileURL(modPath).href);
  const {
    normalizePromoDates,
    mergeImportedPromoDates,
    parsePromoCsvClient,
  } = await import(pathToFileURL(promoModPath).href);

  const zhRaw = JSON.parse(fs.readFileSync(path.join(WEB_ROOT, "src", "locales", "zh.json"), "utf8"));
  const enRaw = JSON.parse(fs.readFileSync(path.join(WEB_ROOT, "src", "locales", "en.json"), "utf8"));
  const zh = flattenKeys(zhRaw);
  const en = flattenKeys(enRaw);
  const zhKeys = Object.keys(zh).sort();
  const enKeys = Object.keys(en).sort();

  // ---- Test 1: 100% locale key parity & deprecated keys removed ----
  test("Locale parity (zh.json vs en.json) & deprecated keys removed", () => {
    const missingInEn = zhKeys.filter((k) => !(k in en));
    const missingInZh = enKeys.filter((k) => !(k in zh));
    assert.deepEqual(missingInEn, [], `Keys missing in en.json: ${missingInEn.join(", ")}`);
    assert.deepEqual(missingInZh, [], `Keys missing in zh.json: ${missingInZh.join(", ")}`);
    for (const k of zhKeys) {
      assert.ok(!k.startsWith("card2.p3"), `Deprecated key remains: ${k}`);
      assert.ok(!k.startsWith("closed.card2Budget"), `Deprecated key remains: ${k}`);
      assert.ok(!k.startsWith("enums.q2Headline"), `Deprecated key remains: ${k}`);
      assert.notEqual(k, "card5.primaryBadge", `Deprecated key remains: ${k}`);
    }
    assert.equal(en["card2.barLabel"], "Pass bar {{pct}}");
    assert.ok(zh["card2.eyebrow"].includes("/ 2"));
    assert.ok(en["card2.eyebrow"].includes("/ 2"));
  });

  // ---- Test: Deprecated-term sweep over all zh.json & en.json string values ----
  test("Deprecated-term sweep over all zh.json and en.json values", () => {
    const zhBanned = ["软预算", "常规额度", "审批上限"];
    const enBanned = ["soft budget", "monthly quota", "approved cap", "approved hard cap"];
    for (const [k, v] of Object.entries(zh)) {
      if (typeof v !== "string") continue;
      for (const term of zhBanned) {
        assert.ok(!v.includes(term), `Deprecated ZH term "${term}" found in ${k}: ${v}`);
      }
    }
    for (const [k, v] of Object.entries(en)) {
      if (typeof v !== "string") continue;
      const lower = v.toLowerCase();
      for (const term of enBanned) {
        assert.ok(!lower.includes(term), `Deprecated EN term "${term}" found in ${k}: ${v}`);
      }
    }
  });

  // Helper to verify a Page 1 state in both locales
  const fmtP1 = (params) => ({
    max85: "$1.8K",
    reqRoi: "11.50",
    hurdleRoi: "14.20",
    sqHit: "92%",
    stopHit: "88%",
    remDays: String(params.remDays ?? 10),
    lo: "$1.2K",
    hi: "$2.0K",
    bestScenario: "偏自然流",
    bestHit: "62%",
    gapPp: "2.50pp",
    passCount: String(params.passCount ?? 1),
    sqLo: "11.00%",
    sqHi: "14.00%",
    marginPp: "1.50pp",
    overPp: "2.10pp",
    actual: "8.50%",
    target: "10.00%",
    spend: "$2.0K",
  });

  // ---- Tests 2-18: All 17 Page 1 MECE states ----
  const p1Cases = [
    [
      "L12_FEAS_SQ_OK_SCALE_CLEAR",
      makeSnapshot({
        obsFee: 0.08,
        targetFee: 0.1,
        sqOk: true,
        actions: [
          makeAction("STOP", { feasible: true, rem_spend_hi: 0, recommended_rem_spend: 0 }),
          makeAction("THROTTLE", { feasible: true, rem_spend_hi: 1000, recommended_rem_spend: 1000 }),
          makeAction("SCALE", { feasible: true, rem_spend_hi: 1800, recommended_rem_spend: 1800, req_plat_roi: 10.2, friction_flags: [] }),
        ],
      }),
      null,
      (zhOut) => {
        assert.ok(!zhOut.includes("压回"), "Should not say 压回 when obs < target & sq_ok");
        assert.ok(!zhOut.includes("超标"), "Should not say 超标 when obs < target & sq_ok");
      },
    ],
    [
      "L12_FEAS_SQ_OK_SCALE_ROI_HURDLE",
      makeSnapshot({
        obsFee: 0.08,
        targetFee: 0.1,
        sqOk: true,
        actions: [
          makeAction("STOP", { feasible: true }),
          makeAction("THROTTLE", { feasible: true }),
          makeAction("SCALE", {
            feasible: true,
            rem_spend_hi: 1800,
            req_plat_roi: 13.5,
            friction_flags: ["ROI_JUMP_GT_20PCT_RISK"],
          }),
        ],
      }),
      null,
    ],
    [
      "L12_FEAS_SQ_OK_SCALE_LOCKED",
      makeSnapshot({ obsFee: 0.08, targetFee: 0.1, sqOk: true, scaleLocked: true }),
      null,
    ],
    [
      "L12_FEAS_SQ_OK_SCALE_CAPPED",
      makeSnapshot({ obsFee: 0.08, targetFee: 0.1, sqOk: true, scaleLocked: false }),
      null,
    ],
    [
      "L12_FEAS_SQ_FAIL_THROTTLE",
      makeSnapshot({
        obsFee: 0.12,
        targetFee: 0.1,
        sqOk: false,
        actions: [
          makeAction("STOP", { feasible: true, p_hit: 0.99 }),
          makeAction("THROTTLE", { feasible: true, rem_spend_hi: 800, recommended_rem_spend: 800 }),
          makeAction("SCALE", {
            feasible: false,
            scale_hurdles: [{ pace_multiplier: 1.2, rem_spend: 1500, daily_spend_avg: 150, req_plat_roi: 14.2, exceeds_roi_cap: false }],
          }),
        ],
      }),
      null,
      (zhOut) => assert.ok(zhOut.includes("扩投需 ROI")),
    ],
    [
      "L12_FEAS_SQ_FAIL_SCALE_ONLY",
      makeSnapshot({
        obsFee: 0.11,
        targetFee: 0.1,
        sqOk: false,
        actions: [
          makeAction("STOP", { feasible: false }),
          makeAction("THROTTLE", { feasible: false }),
          makeAction("SCALE", { feasible: true, rem_spend_lo: 1400, rem_spend_hi: 1900, req_plat_roi: 13.8 }),
        ],
      }),
      null,
    ],
    [
      "L12_FEAS_SQ_FAIL_STOP_ONLY",
      makeSnapshot({
        obsFee: 0.11,
        targetFee: 0.1,
        sqOk: false,
        remainingDays: 6,
        actions: [
          makeAction("STOP", { feasible: true, p_hit: 0.88 }),
          makeAction("THROTTLE", { feasible: false }),
          makeAction("SCALE", { feasible: false }),
        ],
      }),
      null,
    ],
    [
      "L12_BORDERLINE",
      makeSnapshot({
        verdict: "BORDERLINE",
        reasonCode: "BORDERLINE_SENSITIVE_OR_APPROVAL_NEEDED",
        sqOk: false,
        probs: { lo: 0.4, mid: 0.62, hi: 0.55 },
        bestPHit: 0.62,
      }),
      null,
    ],
    [
      "L12_INFEASIBLE",
      makeSnapshot({
        verdict: "INFEASIBLE",
        reasonCode: "INFEASIBLE_ALL_SCENARIOS",
        sqOk: false,
        obsFee: 0.125,
        targetFee: 0.1,
        probs: { lo: 0.1, mid: 0.15, hi: 0.2 },
        bestPHit: 0.2,
      }),
      null,
    ],
    [
      "L0_COMMON_SQ_OK",
      makeSnapshot({ tier: "L0", isL0: true, reasonCode: "L0_COMMON_FEASIBLE", l0Common: true, sqOk: true }),
      null,
    ],
    [
      "L0_COMMON_SQ_FAIL",
      makeSnapshot({ tier: "L0", isL0: true, reasonCode: "L0_COMMON_FEASIBLE", l0Common: true, sqOk: false }),
      null,
    ],
    [
      "L0_PARTIAL",
      makeSnapshot({
        tier: "L0",
        isL0: true,
        verdict: "BORDERLINE",
        reasonCode: "L0_PARTIAL_SCENARIO_FEASIBLE",
        l0Common: false,
        l0ByScenario: { lo: true, mid: false, hi: true },
        sqOk: false,
      }),
      null,
      (_zhOut, state) => {
        assert.equal(state.params.passCount, 2);
        assert.deepEqual(state.l0Dots, { lo: "pass", mid: "fail", hi: "pass" });
      },
    ],
    [
      "L0_INFEASIBLE",
      makeSnapshot({
        tier: "L0",
        isL0: true,
        verdict: "INFEASIBLE",
        reasonCode: "L0_INFEASIBLE",
        l0Common: false,
        l0ByScenario: { lo: false, mid: false, hi: false },
        sqOk: false,
        targetFee: 0.1,
        actions: [
          makeAction("STOP", { feasible: false }),
          makeAction("THROTTLE", { feasible: false }),
          makeAction("SCALE", { feasible: false }),
        ],
      }),
      null,
      (_zhOut, state) => {
        assert.equal(state.rightKpiValue, 0.1);
        assert.equal(state.rightKpiLabelKey, "card1.legendTarget");
        assert.deepEqual(state.l0Dots, { lo: "fail", mid: "fail", hi: "fail" });
      },
    ],
    ["CLOSED_MET", null, makeClosed({ achieved: true, obsFeeRatio: 0.085, target: 0.1 })],
    ["CLOSED_MISS_FINITE", null, makeClosed({ achieved: false, obsFeeRatio: 0.121, target: 0.1 })],
    ["CLOSED_MISS_INF", null, makeClosed({ achieved: false, obsFeeRatio: "INF", target: 0.1 })],
    [
      "CLOSED_NO_DATA",
      null,
      makeClosed({ achieved: null, obsFeeRatio: null, obsSpend: 0, target: 0.1 }),
      (zhOut) => assert.ok(!zhOut.includes("超出"), "CLOSED_NO_DATA must never say 超出"),
    ],
  ];

  for (const [expectedKey, snap, closed, extraAssert] of p1Cases) {
    test(`Page 1 state: ${expectedKey}`, () => {
      const state = resolveInsightPage1State(snap, closed, "mid");
      assert.equal(state.key, expectedKey);
      const fmt = fmtP1(state.params);
      const zhHead = render(zh, state.headlineKey, fmt);
      const zhSub = state.sublineKey ? render(zh, state.sublineKey, fmt) : "";
      const enHead = render(en, state.headlineKey, fmt);
      const enSub = state.sublineKey ? render(en, state.sublineKey, fmt) : "";
      assertCleanRendered(zhHead + zhSub, `zh:${expectedKey}`);
      assertCleanRendered(enHead + enSub, `en:${expectedKey}`);
      if (extraAssert) extraAssert(zhHead + " " + zhSub, state);
    });
  }

  // Test scenario-specific right KPI projection & no-hurdle throttle variant & infeasible no-gap variant
  test("Page 1 edge checks: scenario KPI, throttle no-hurdle, infeasible no-gap", () => {
    const throttleWithProj = makeAction("THROTTLE", {
      feasible: true,
      rem_spend_hi: 900,
      fee_ratio_p50: 0.081,
      projections_by_scenario: {
        lo: { fee_ratio_p10: 0.07, fee_ratio_p50: 0.079, fee_ratio_p90: 0.088, deterministic_fee_ratio: null, p_hit: 0.9 },
        mid: { fee_ratio_p10: 0.072, fee_ratio_p50: 0.084, fee_ratio_p90: 0.095, deterministic_fee_ratio: null, p_hit: 0.85 },
        hi: { fee_ratio_p10: 0.075, fee_ratio_p50: 0.091, fee_ratio_p90: 0.099, deterministic_fee_ratio: null, p_hit: 0.8 },
      },
    });
    const snap = makeSnapshot({ sqOk: false, actions: [makeAction("STOP"), throttleWithProj, makeAction("SCALE")] });
    const sHi = resolveInsightPage1State(snap, null, "hi", throttleWithProj);
    assert.equal(sHi.rightKpiValue, 0.091);
    assert.equal(sHi.sublineKey, "card2.p1.L12_FEAS_SQ_FAIL_THROTTLE.subNoHurdle");
    const renderedNoHurdle = render(zh, sHi.sublineKey, fmtP1(sHi.params));
    assert.ok(!renderedNoHurdle.includes("扩投需 ROI"));

    const infUnderTarget = makeSnapshot({
      verdict: "INFEASIBLE",
      reasonCode: "INFEASIBLE_ALL_SCENARIOS",
      sqOk: false,
      obsFee: 0.09,
      targetFee: 0.1,
    });
    const sInf = resolveInsightPage1State(infUnderTarget, null, "mid");
    assert.equal(sInf.sublineKey, "card2.p1.L12_INFEASIBLE.subNoGap");
    assert.ok(!render(zh, sInf.sublineKey, fmtP1(sInf.params)).includes("已高于目标"));
  });

  // ---- Tests 19-24: All 6 Page 2 MECE states + zero future leakage ----
  const mkRow = (date, gmv, isPromo = 0) => ({
    date,
    gmv_local: gmv,
    gr_local: null,
    refund_local: null,
    spend_ad: 100,
    spend_other_ad: 0,
    ad_gr_ad: null,
    attr_share: null,
    is_promo: isPromo,
  });

  const p2Cases = [
    ["NO_GMV", [mkRow("2025-12-01", 0), mkRow("2025-12-02", 0), mkRow("2025-12-12", 99999, 1)], "2025-12-02", false],
    ["FIRST_DAY", [mkRow("2025-12-01", 5000), mkRow("2025-12-02", 12000, 1)], "2025-12-01", false],
    ["PROMO_PEAK", [mkRow("2025-12-01", 1000), mkRow("2025-12-02", 1000), mkRow("2025-12-12", 3500, 1)], "2025-12-15", false],
    ["REGULAR_PEAK_WITH_PROMO", [mkRow("2025-12-01", 5000), mkRow("2025-12-12", 2000, 1)], "2025-12-15", false],
    ["NO_PROMO_VOLATILE", [mkRow("2025-12-01", 1000), mkRow("2025-12-02", 1000), mkRow("2025-12-03", 4000), mkRow("2025-12-20", 99999, 1)], "2025-12-03", false],
    ["NO_PROMO_STEADY", [mkRow("2025-12-01", 1000), mkRow("2025-12-02", 1100), mkRow("2025-12-03", 1050), mkRow("2025-11-11", 99999, 1)], "2025-12-31", true],
  ];

  for (const [expectedKey, rows, dDate, isClosed] of p2Cases) {
    test(`Page 2 state (causal): ${expectedKey}`, () => {
      const state = resolveInsightPage2State(rows, dDate, isClosed);
      assert.equal(state.key, expectedKey);
      const zhParams = {
        scope: render(zh, state.params.scopeKey),
        date: state.params.date ?? "12-01",
        val: "$5K",
        mult: "3.5",
        peakDate: state.params.peakDate ?? "12-12",
        promoShare: "64%",
        promoDays: String(state.params.promoDays ?? 0),
        avgGmv: "$1.2K",
        days: String(state.params.days ?? 3),
      };
      const enParams = { ...zhParams, scope: render(en, state.params.scopeKey) };
      const zhText = render(zh, state.headlineKey, zhParams) + " " + render(zh, state.sublineKey, zhParams);
      const enText = render(en, state.headlineKey, enParams) + " " + render(en, state.sublineKey, enParams);
      assertCleanRendered(zhText, `zh:p2:${expectedKey}`);
      assertCleanRendered(enText, `en:p2:${expectedKey}`);
      if (state.promoDays === 0) {
        assert.ok(!zhText.includes("大促拉动"), `[${expectedKey}] must not claim 大促拉动 when promoDays=0`);
        assert.ok(!zhText.includes("（大促）"), `[${expectedKey}] must not label promo peak when promoDays=0`);
      }
      if (expectedKey === "NO_PROMO_VOLATILE" || expectedKey === "NO_PROMO_STEADY") {
        assert.equal(state.promoDays, 0, "Future/cross-month promo rows leaked into Page 2!");
      }
    });
  }

  // ---- Tests 25-29: All 3 Card 5 Pivot Tiers (incl. Tier 2 sub-reasons) ----
  test("Card 5 Tier 1 (INFEASIBLE)", () => {
    const s = resolveCard5PivotTier(makeSnapshot({ verdict: "INFEASIBLE", reasonCode: "INFEASIBLE_ALL_SCENARIOS" }));
    assert.equal(s.tier, 1);
    assert.equal(s.badgeKey, "card5.tier1Badge");
    assertCleanRendered(render(zh, s.badgeKey) + render(zh, s.guidanceKey), "card5:t1");
  });

  test("Card 5 Tier 2a (BORDERLINE)", () => {
    const s = resolveCard5PivotTier(makeSnapshot({ verdict: "BORDERLINE" }));
    assert.equal(s.tier, 2);
    assert.equal(s.reason, "BORDERLINE");
    assertCleanRendered(render(zh, s.badgeKey) + render(zh, s.guidanceKey), "card5:t2a");
  });

  test("Card 5 Tier 2b (SCALE-only ROI jump)", () => {
    const snap = makeSnapshot({
      sqOk: false,
      actions: [
        makeAction("STOP", { feasible: false }),
        makeAction("THROTTLE", { feasible: false }),
        makeAction("SCALE", {
          feasible: true,
          daily_spend_avg: 240,
          req_plat_roi: 14.5,
          friction_flags: ["ROI_JUMP_GT_20PCT_RISK"],
        }),
      ],
    });
    const s = resolveCard5PivotTier(snap);
    assert.equal(s.tier, 2);
    assert.equal(s.reason, "SCALE_ONLY_ROI_JUMP");
    assertCleanRendered(render(zh, s.guidanceKey, { daily: "$240", roi: "14.50" }), "card5:t2b");
  });

  test("Card 5 Tier 2c (STOP-only cold start)", () => {
    const snap = makeSnapshot({
      sqOk: false,
      remainingDays: 9,
      actions: [
        makeAction("STOP", { feasible: true, friction_flags: ["COLD_START_RISK_GT_5D"] }),
        makeAction("THROTTLE", { feasible: false }),
        makeAction("SCALE", { feasible: false }),
      ],
    });
    const s = resolveCard5PivotTier(snap);
    assert.equal(s.tier, 2);
    assert.equal(s.reason, "STOP_ONLY_COLD_START");
    assertCleanRendered(render(zh, s.guidanceKey, { days: "9" }), "card5:t2c");
  });

  test("Card 5 Tier 3 (FEASIBLE -> null badge AND null guidance)", () => {
    const s = resolveCard5PivotTier(makeSnapshot({ verdict: "FEASIBLE", sqOk: true }));
    assert.equal(s.tier, 3);
    assert.equal(s.badgeKey, null);
    assert.equal(s.guidanceKey, null);
  });

  // ---- Tests 30-34: All 5 Card 3 SCALE detail modes ----
  test("Card 3 SCALE detail modes (5/5)", () => {
    const baseSnap = makeSnapshot({ sqOk: true, scaleLocked: false });
    assert.equal(resolveScaleDetailMode(baseSnap, makeAction("SCALE", { feasible: true })), "FEASIBLE");
    assert.equal(
      resolveScaleDetailMode(makeSnapshot({ sqOk: true, scaleLocked: true }), makeAction("SCALE", { feasible: false })),
      "UNLOCK_BUDGET",
    );
    assert.equal(
      resolveScaleDetailMode(
        makeSnapshot({ sqOk: false }),
        makeAction("SCALE", {
          feasible: false,
          scale_hurdles: [{ pace_multiplier: 1.2, rem_spend: 1200, daily_spend_avg: 120, req_plat_roi: 14.0, exceeds_roi_cap: false }],
        }),
      ),
      "HURDLE_REACHABLE",
    );
    assert.equal(
      resolveScaleDetailMode(
        makeSnapshot({ sqOk: false }),
        makeAction("SCALE", {
          feasible: false,
          scale_hurdles: [{ pace_multiplier: 1.2, rem_spend: 1200, daily_spend_avg: 120, req_plat_roi: 25.0, exceeds_roi_cap: true }],
        }),
      ),
      "HURDLE_OVER_CAP",
    );
    assert.equal(resolveScaleDetailMode(makeSnapshot({ sqOk: false }), makeAction("SCALE", { feasible: false })), "NO_ROI_DATA");
  });

  // ---- Test 35: Sweep every precomputed snapshot in web/public/demo/offline_snapshots.json ----
  test("Sweep offline_snapshots.json with zero errors", () => {
    const offPath = path.join(WEB_ROOT, "public", "demo", "offline_snapshots.json");
    const offlineMap = JSON.parse(fs.readFileSync(offPath, "utf8"));
    const entries = Object.entries(offlineMap);
    assert.ok(entries.length > 0, "offline_snapshots.json should not be empty");
    for (const [key, snap] of entries) {
      const p1 = resolveInsightPage1State(snap, null, snap.q2_feasibility.active_scenario ?? "mid");
      assert.ok(p1.headlineKey in zh, `[${key}] missing headline key ${p1.headlineKey}`);
      const c5 = resolveCard5PivotTier(snap);
      assert.ok([1, 2, 3].includes(c5.tier));
      const scaleCard = snap.q3_actions.actions.find((a) => a.action_type === "SCALE") ?? null;
      const mode = resolveScaleDetailMode(snap, scaleCard);
      assert.ok(
        ["FEASIBLE", "UNLOCK_BUDGET", "HURDLE_REACHABLE", "HURDLE_OVER_CAP", "NO_ROI_DATA"].includes(mode),
      );
    }
  });

  // ---- Test 36: Promo Calendar CSV parser & normalize/merge helpers ----
  test("promoCalendar CSV parsing, BOM handling, date formats & union merge", () => {
    const csvText = [
      "\uFEFF日期,是否大促,活动名称",
      "2026-01-15,1,Payday",
      "2026/02/02,是,2.2 Double Day",
      "03/03/2026,promo,3.3 Double Day",
      "2026-03-15,0,Regular Day",
      "2026-01-15,0,Duplicate prefers max=1",
    ].join("\r\n");
    const parsed = parsePromoCsvClient(csvText);
    assert.deepEqual(parsed.dates, ["2026-01-15", "2026-02-02", "2026-03-03"]);
    assert.deepEqual(parsed.monthsCovered, ["2026-01", "2026-02", "2026-03"]);
    assert.equal(parsed.totalRowsRead, 4);

    assert.deepEqual(
      normalizePromoDates(["2026-02-30", "2026-01-10", "bad", "2026-01-10"]),
      ["2026-01-10"],
    );
    assert.deepEqual(
      mergeImportedPromoDates(["2026-01-05", "2026-02-01"], ["2026-01-15"]),
      ["2026-01-05", "2026-01-15", "2026-02-01"],
    );
    assert.deepEqual(
      mergeImportedPromoDates(["2026-01-05", "2026-02-01"], ["2026-01-15"], {
        replaceMonths: ["2026-01"],
      }),
      ["2026-01-15", "2026-02-01"],
    );
    assert.throws(() => parsePromoCsvClient("event_name,note\nSale,Test"), /date/i);
    assert.throws(() => parsePromoCsvClient("date,is_promo\n2026-02-30,1"), /Invalid date/i);
  });

  // ---- Test 37: Page 2 respects exogenous promoDates Set override ----
  test("resolveInsightPage2State respects promoDates Set override", () => {
    const rows = [
      mkRow("2025-12-01", 1000, 0),
      mkRow("2025-12-02", 1000, 0),
      mkRow("2025-12-12", 4000, 1),
    ];
    // Without override -> PROMO_PEAK
    assert.equal(resolveInsightPage2State(rows, "2025-12-15", false).key, "PROMO_PEAK");
    // Clearing 2025-12-12 in override Set -> NO_PROMO_VOLATILE
    const cleared = resolveInsightPage2State(rows, "2025-12-15", false, new Set());
    assert.equal(cleared.key, "NO_PROMO_VOLATILE");
    assert.equal(cleared.promoDays, 0);
    // Marking a previously regular peak day as promo via override Set -> PROMO_PEAK
    const regRows = [
      mkRow("2026-01-01", 1000, 0),
      mkRow("2026-01-02", 1000, 0),
      mkRow("2026-01-05", 5000, 0),
    ];
    const promoted = resolveInsightPage2State(
      regRows,
      "2026-01-09",
      false,
      new Set(["2026-01-05"]),
    );
    assert.equal(promoted.key, "PROMO_PEAK");
    assert.equal(promoted.promoDays, 1);
  });

  // ---- Test: Sticky-action resolution (P2-1) ----
  test("resolveNextSelectedAction avoids sticky STOP and honors explicit user pins", () => {
    const stopOnlySnap = makeSnapshot({
      actions: [
        makeAction("STOP", { feasible: true }),
        makeAction("THROTTLE", { feasible: false }),
        makeAction("SCALE", { feasible: false }),
      ],
    });
    const throttleFeasSnap = makeSnapshot({
      actions: [
        makeAction("STOP", { feasible: true }),
        makeAction("THROTTLE", { feasible: true }),
        makeAction("SCALE", { feasible: false }),
      ],
    });
    const scaleOnlySnap = makeSnapshot({
      actions: [
        makeAction("STOP", { feasible: false }),
        makeAction("THROTTLE", { feasible: false }),
        makeAction("SCALE", { feasible: true }),
      ],
    });
    const stopInfeasScaleBlockedSnap = makeSnapshot({
      actions: [
        makeAction("STOP", { feasible: false }),
        makeAction("THROTTLE", { feasible: true }),
        makeAction("SCALE", { feasible: false }),
      ],
    });

    // 1. Unpinned snapshot recovers from STOP to THROTTLE / SCALE when relaxed.
    assert.deepEqual(resolveNextSelectedAction(stopOnlySnap, null), {
      actionType: "STOP",
      nextPin: null,
    });
    assert.deepEqual(resolveNextSelectedAction(throttleFeasSnap, null), {
      actionType: "THROTTLE",
      nextPin: null,
    });
    assert.deepEqual(resolveNextSelectedAction(scaleOnlySnap, null), {
      actionType: "SCALE",
      nextPin: null,
    });
    const allFeasSnap = makeSnapshot({
      actions: [
        makeAction("STOP", { feasible: true }),
        makeAction("THROTTLE", { feasible: true }),
        makeAction("SCALE", { feasible: true }),
      ],
    });
    assert.deepEqual(resolveNextSelectedAction(allFeasSnap, null), {
      actionType: "SCALE",
      nextPin: null,
    });
    assert.equal(pickPreferredAction(null), "THROTTLE");
    assert.deepEqual(resolveNextSelectedAction(null, null), {
      actionType: "THROTTLE",
      nextPin: null,
    });

    // 2. Explicit user pin to STOP stays on STOP while feasible (same context), drops when infeasible.
    assert.deepEqual(resolveNextSelectedAction(throttleFeasSnap, "STOP"), {
      actionType: "STOP",
      nextPin: "STOP",
    });
    assert.deepEqual(resolveNextSelectedAction(stopInfeasScaleBlockedSnap, "STOP"), {
      actionType: "THROTTLE",
      nextPin: null,
    });

    // 3. Explicit user pin to inspectable infeasible SCALE stays on SCALE.
    assert.deepEqual(resolveNextSelectedAction(stopInfeasScaleBlockedSnap, "SCALE"), {
      actionType: "SCALE",
      nextPin: "SCALE",
    });
  });

  console.log(`COPY_MATRIX_PASS: ${passed}/${passed} checks passed (locale keys: ${zhKeys.length} zh == ${enKeys.length} en)`);
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}
