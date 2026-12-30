# ARCHITECTURE.md — 跨境电商费比决策平台单一事实源工程架构设计（v2.6）

> **文档状态**：v2.6 冻结版（全面对齐 `BUSINESS_BRIEF.md` v0.4、`PROBLEM_CHARTER_v0.1.md`、`DATA_CONTRACT.md` v1.4、`MATH_SPEC.md` v1.7 与 `DEV_TEST_PROTOCOL.md` v1.0）
> **更新日期**：2026-12-30  
> **架构核心原则**：单一事实源（SSOT）防数值打架 · 计算与展示彻底解耦 · 因果计算不泄漏 · 币种/平台/渠道可插拔 · 双语交互与脱敏内建

---

## 1. 架构总览、单向数据流与因果计算边界

为根治旧原型“同一视图不同板块各自计算导致数字前后矛盾”的痛点，并严格保障 `MATH_SPEC.md` v1.7 的**无未来泄漏**、**脱敏缩放不变性**与**多生命周期兼容（L0/L1/L2）**，系统采用**四层单向数据流架构**：

| 架构分层 | 职责边界 | 严禁事项（红线） |
|---|---|---|
| **1. 数据接入与契约层（`adapters/`）** | 解析上传的 Excel/CSV 或未来拉取平台 API；执行列映射、Tier 3 脏表拒绝与 `Pydantic` 强校验，输出未含任何依赖 $\tau$ 衍生字段的原始规范表 `RawCanonicalTable` | 严禁读取 `计算宽表`/`输入 基础设置`/`附录公司统计原表`；**严禁在接入层跨全表预计算 `is_cold_start` 或汇率**（防止 $\tau$ 滑动或回测时引入未来泄漏） |
| **2. 纯数学决策内核（`engine/`）** | 无状态、确定性（固定随机种子）的纯 Python 计算内核，针对给定决策时点 $\tau$ 按严格无环流水线执行 `MATH_SPEC.md` v1.7 全部计算，输出唯一原子快照 **`DecisionSnapshot`** | 严禁耦合 UI 文案、语言包或数据库状态；严禁在内核外分散计算任何业务指标 |
| **3. 薄接口与编排层（`api/`）** | 提供无状态 REST 接口（数据上传校验、实时情景重算、脱敏演示模式、条件回测导出），将 `DecisionSnapshot` 原样序列化交付前端 | 严禁在 API 层二次加工、兜底覆盖或裁剪内核输出的判定与区间 |
| **4. 双语交互式决策前端（`web/`）** | 围绕 Q1 → Q2 → Q3 → Q4 决策流渲染引导界面、不确定性包络图与情景滑块；负责多语言（默认英文 + 中文切换）与金额格式化 | **严禁在前端 JS/TS 中重算 ROI、费比、所需消耗或达标概率**；所有数字与状态 100% 读取自同一 `DecisionSnapshot` |

### 内核严格无环计算流水线（对应 `MATH_SPEC.md` v1.7 §2–§5）

为杜绝模块串联冲突（如 D2/D4/D5/M1/R1–R3 已暴露的隐式耦合），`engine/` 内部强制按以下 6 步单向 DAG 执行，每步只消费上一步的确定输出（且全部历史切片严格截断至 $t \le \tau$）：

```text
RawCanonicalTable (t <= τ) + StorePolicyConfig + ScenarioOverrides
  │
  ├─► 1. preprocess.py       因果冷启动标记 is_cold_start (连续3日正GMV之前) + 有效本币 G_eff + 多渠道支出加总
  ├─► 2. fx_calibrator.py    双侧行无泄漏汇率校准 ê_{m,τ} (纯经营历史月保留本币供 L2)；配置项统一折算至币种 C
  ├─► 3. router.py           构造 W_τ / W_τ^np / W_τ^p 与 G_ref；执行结构路由 (L0 → L2 → L1)
  ├─► 4. estimator.py        [仅 L1/L2] 本币 L2 星期回归 → 非大促 WLS & 质心 → 若 b̂1 <= 0 降级 L0 (单点 Ω_L0={(Ḡ_w,0)})
  │                          → 截断观测拟合线 & 三档斜率情景 (lo/mid/hi) → 加权控消耗 ψ̂_promo → 加权中心化 MBB
  ├─► 5. accounting.py       成对掩码 P_τ 聚合 + 三态预算边界 (S_cap / B_rem^soft) + 零分母防护 + 主不等式分域 + 扩投段护栏 C_hard (ROI_guard)
  └─► 6. solver.py           Q1 → Q2 (L1/L2 概率 / L0 交集) → Q3 (含 m=0 扩投门禁与维持现状项) → Q4 (双前置门禁 + 三档包络)
                             ──► DecisionSnapshot (原子单一事实源)
```

---

## 2. 洁净室代码仓库结构

```text
fee-ratio-decision-engine/
├── docs/                                # 洁净室冻结规格文档（唯一真相源）
│   ├── business_brief_md_v0_4.md
│   ├── problem_charter_v0_1.md
│   ├── data_contract.md                 # v1.4 冻结版
│   ├── eda_identifiability_audit.md     # v1.1 定稿
│   ├── math_spec_v1_7.md                # v1.7 冻结版
│   ├── architecture.md                  # v2.6 冻结版（本文档）
│   ├── FRONTEND_SPEC.md                 # v1.0 冻结版：单视图五卡 Bento 前端规范
│   ├── DEV_TEST_PROTOCOL.md             # v1.0 冻结版（开发与测试协同治理规则）
│   └── validation/
│       ├── STRESS_TEST_AUDIT_RESPONSE.md # v1.0 脱敏公开评审响应与 v1.6 草案
│       └── internal/                    # [gitignore] 本地未脱敏压力测试方案与交接文档
├── 源数据/                              # [gitignore] 本地原始业务数据（严禁入库或修改）
├── reports/                             # [gitignore] 本地压力测试运行产物（report.md / summary.json）
├── scripts/
│   ├── generate_demo_artifacts.py       # 脱敏演示集与离线快照矩阵生成脚本
│   └── internal/                        # [gitignore] 本地内部压力验证脚本（含 Tier 3 对照读取）
├── data/
│   ├── demo_anonymized/                 # 等比例缩放脱敏后的演示数据集（含 8–11 月纯经营侧 + 12–1 月双侧）
│   └── promo_presets/                   # 可插拔多国大促日历模板（VN/TH/ID/MY/US 等）
├── src/
│   ├── schemas/                         # Pydantic v2 强类型契约（零歧义接口，无算法逻辑）
│   │   ├── exceptions.py                # 共享领域异常（Tier3SheetForbiddenError, FxCalibrationError, InvalidDecisionDateError）
│   │   ├── data_contract.py             # CanonicalDailyRow, StorePolicyConfig, EvaluateRequest, ScenarioOverrides
│   │   ├── snapshot.py                  # DecisionSnapshot（前后端唯一数据契约）
│   │   └── backtest.py                  # BacktestReport, OriginBacktestResult, BacktestMetricSummary
│   ├── adapters/                        # 数据源适配器（可插拔扩展，严禁含 τ 相关计算）
│   │   ├── base.py                      # DataSourceAdapter 抽象协议
│   │   ├── excel_csv_adapter.py         # 手工上传解析器（含 Tier 3 脏表拒绝与多表拼接）
│   │   ├── tiktok_api_adapter.py        # 预留：Shop Analytics + Ads Report API 接入位
│   │   └── anonymizer.py                # 公开演示脱敏器（店铺匿名化 + 金额等比例缩放 c）
│   ├── engine/                          # 纯数学决策内核（100% 对应 MATH_SPEC.md v1.7）
│   │   ├── preprocess.py                # 因果冷启动标记、G_eff 与多渠道支出加总
│   │   ├── fx_calibrator.py             # 严格 t<=τ 抗离群中位数汇率自校准 + 配置项币种折算
│   │   ├── router.py                    # W_τ/W_τ^np 划分、G_ref 归一化尺度与 MECE 路由
│   │   ├── estimator.py                 # 本币 L2 星期回归、非大促 WLS、b̂1<=0 降级、加权 ψ̂_promo 与加权中心化 MBB
│   │   ├── accounting.py                # Layer 1：P_τ 聚合、三态预算边界、零分母规则、主不等式分域与扩投段 ROI_guard 护栏
│   │   ├── month_end.py                 # Layer-1 确定性月末结账汇总，H=0，不含随机求解
│   │   └── solver.py                    # Q1–Q4 级联求解（含 L0 交集判定、m=0 门禁与 Q4 双门禁）→ DecisionSnapshot
│   ├── evaluation/                      # 学术诚实回测与消融实验流水线
│   │   ├── baselines.py                 # 同条件输入 {S_t^actual} 的 Baseline 0 与 Baseline 1
│   │   └── rolling_backtest.py          # 严格 t<=τ 条件滚动回测（含 L0 原点单独标注与同集汇总）
│   └── api/
│       ├── schemas.py                   # API 边界 Pydantic v2 请求/响应契约
│       └── main.py                      # FastAPI 薄接口层（/health, /validate, /evaluate, /month-end-summary, /backtest, /demo, /promo-presets）
├── web/                                 # 双语交互式决策前端（React 18 + TypeScript + Urbanist / Lieflat SVG）
│   ├── public/demo/                     # 静态脱敏演示与离线快照资源（零冷启动回退模式）
│   ├── src/theme/                       # customTokens.ts（锁定自定义高对比配色与动效常量）
│   ├── src/types/                       # 与 DecisionSnapshot / BacktestReport / API 严格对齐的 TS 类型
│   ├── src/services/
│   │   ├── api.ts                       # 后端 API 调用封装与离线快照回退加载器
│   │   └── storeStorage.ts              # localStorage 多店铺原始表持久化
│   ├── src/locales/                     # en.json（默认英文） / zh.json（中文）
│   ├── src/components/
│   │   ├── charts/
│   │   │   ├── HeroStatementChart.tsx       # Hero 主卡状态曲线图
│   │   │   ├── F9BridgeWaterfallChart.tsx   # 双口径桥接瀑布图
│   │   │   ├── F3HairlineAreaChart.tsx      # 现状延续与包络面积图
│   │   │   ├── L3BarcodeLollipopChart.tsx   # 分布/概率条码棒棒糖图
│   │   │   ├── F2HairlineLineChart.tsx      # 回测误差折线图
│   │   │   └── useChartReveal.ts            # 图表进场动效 Hook
│   │   ├── BentoDashboard.tsx           # 单视图五卡 Bento 主看板容器
│   │   ├── HeroCard.tsx                 # Hero 主卡（核心达标判定与现状汇总）
│   │   ├── InsightCard.tsx              # 关键洞察与弹性/概率提示卡
│   │   ├── ActionTableCard.tsx          # 停投/缩投/扩投动作对比表卡
│   │   ├── DualCaliberBridgeCard.tsx    # 双口径折算桥接卡（平台 ROI ↔ 公司费比）
│   │   ├── Q4PivotCard.tsx              # Q4 转向冲 GMV 蓄水与日度分配卡
│   │   ├── PolicyBar.tsx                # 粘性玻璃顶栏（店铺/日期/策略配置）
│   │   ├── UploadModal.tsx              # Excel/CSV 上传校验与大促预设弹窗
│   │   ├── EvidenceDrawer.tsx           # 折叠抽屉：方法论、F2 回测误差对比与审计追踪
│   │   └── L0SliderPanel.tsx            # L0 手动基线与放量弹性调节面板
│   └── src/hooks/useDecisionSnapshot.ts # 唯一状态订阅 Hook（防抖调用 /evaluate）
└── tests/
    ├── test_invariants.py               # 黑盒门禁：缩放不变性、多币种等价、大促质心锚定、MBB 中心化与单调性、零分母一致性
    ├── test_fx_and_contract.py          # 黑盒门禁：Tier 3 隔离、因果冷启动、8-11月 L2 无 NaN、配置币种折算、b̂1<=0 降级与 L0 交集
    ├── test_backtest_no_leakage.py      # 黑盒门禁：t<=τ 零泄漏、同条件 {S_t^actual} 与同非 L0 评估集断言
    └── unit/                            # 白盒单测层：边界 Schema 校验、适配器、API 契约（test_api.py）、月末汇总（test_month_end.py）与内核原语单测
```

---

## 3. 前后端核心接口契约：`EvaluateRequest` 与 `DecisionSnapshot`

### 3.1 请求契约：`EvaluateRequest`（对应 `DATA_CONTRACT.md` v1.4 §2.1）

```json
{
  "decision_date": "2025-12-20",
  "policy": {
    "store_id": "Store_Alpha_SEA",
    "local_currency": "VND",
    "ad_currency": "USD",
    "target_fee_ratio": 0.10,
    "target_gmv_ref": 50000.0,
    "target_gmv_currency": "USD",
    "monthly_budget_quota": 4500.0,
    "monthly_budget_quota_ratio": null,
    "remaining_approved_cap": null,
    "budget_currency": "USD",
    "fallback_fx_rate": null,
    "platform_roi_cap": 20.0,
    "deduct_refund_in_gmv": false
  },
  "overrides": {
    "promo_multiplier": null,
    "slope_multipliers": null,
    "l0_manual_scenarios": null,
    "l0_reference_daily_spend": null
  }
}
```
*(注：① `target_gmv_currency` 与 `budget_currency` 若非空，必须属于 `{local_currency, ad_currency}`；② 显式 `monthly_budget_quota` 优先于 `monthly_budget_quota_ratio`，后者为无量纲比率，脱敏时严禁缩放；③ 当 `l0_manual_scenarios` 由运营在 L0 模式或 $\hat{b}_1 \le 0$ 降级后传入时，结构为 `[{"g0": ..., "m": ...}]`，支持单点或 `{lo, mid, hi}` 三档，其中 `g0` 与 `l0_reference_daily_spend` 均按统一引擎币种 `ad_currency` 计价（脱敏时等比例缩放），`m` 无量纲不缩放。)*

### 3.2 唯一原子输出契约：`DecisionSnapshot`（100% 对齐 `MATH_SPEC.md` v1.7）

每当用户调整决策日期 $\tau$、政策参数或滑块时，后端在 `< 100ms` 内原子重算并返回完整快照，彻底消除局部刷新导致的前后矛盾：

```json
{
  "meta": {
    "store_alias": "Store_Alpha_SEA",
    "decision_date": "2025-12-20",
    "month_total_days": 31,
    "remaining_days": 11,
    "capability_tier": "L2",
    "is_deterministic_l0": false,
    "l0_reason": null,
    "display_currency": "USD",
    "local_currency": "VND",
    "fx_calibration": {
      "rate_local_per_ad": 26360.0,
      "method": "ROBUST_MEDIAN_NATIVE",
      "valid_days_used": 20,
      "fallback_warning": false
    },
    "budget_state": {
      "monthly_budget_quota": 4500.0,
      "remaining_soft_budget": 608.37,
      "effective_search_cap": 608.37,
      "budget_confirmed": true,
      "scale_locked_by_unconfirmed_budget": false
    },
    "l0_slider_reference": null,
    "is_anonymized_demo": true
  },
  "q1_status": {
    "obs_spend": 3891.63,
    "obs_gmv": 33928.77,
    "obs_fee_ratio": 0.1147,
    "target_fee_ratio": 0.1000,
    "paired_coverage_days": 20,
    "obs_total_days": 20,
    "obs_plat_roi": 9.46,
    "obs_kappa": 0.922,
    "recent_subsidy_factor_s": 0.898,
    "recent_attr_share_a": 0.962,
    "status_quo": {
      "rem_spend_plan": 1820.50,
      "fee_ratio_p10": 0.098,
      "fee_ratio_p50": 0.106,
      "fee_ratio_p90": 0.115,
      "deterministic_fee_ratio_range": null,
      "p_hit": 0.18
    }
  },
  "q2_feasibility": {
    "verdict": "FEASIBLE",
    "active_threshold_theta": 0.70,
    "active_scenario": "mid",
    "p_hit_soft_base": 0.96,
    "p_hit_all_by_scenario": { "lo": 0.99, "mid": 0.96, "hi": 0.42 },
    "best_p_hit_all": 0.99,
    "l0_common_feasible": null,
    "master_regime_by_scenario": { "lo": "A", "mid": "A", "hi": "A" },
    "stop_headroom_delta0_mid": 1124.50,
    "guardrail": {
      "high_spend_kappa": 0.922,
      "high_spend_plat_roi": 9.46,
      "roi_guard_cap": 20.0
    },
    "reason_code": "FEASIBLE_WITHIN_SOFT_BUDGET"
  },
  "q3_actions": {
    "effective_scenario": "mid",
    "status_quo_feasible": false,
    "actions": [
      {
        "action_type": "STOP",
        "feasible": true,
        "rem_spend_lo": 0.0,
        "rem_spend_hi": 0.0,
        "recommended_rem_spend": 0.0,
        "daily_spend_avg": 0.0,
        "req_plat_roi": null,
        "fee_ratio_p10": 0.072,
        "fee_ratio_p50": 0.079,
        "fee_ratio_p90": 0.087,
        "deterministic_fee_ratio": null,
        "p_hit": 0.96,
        "friction_flags": ["COLD_START_RISK_GT_5D"]
      },
      {
        "action_type": "THROTTLE",
        "feasible": true,
        "rem_spend_lo": 0.0,
        "rem_spend_hi": 608.37,
        "recommended_rem_spend": 304.19,
        "daily_spend_avg": 27.65,
        "req_plat_roi": null,
        "fee_ratio_p10": 0.076,
        "fee_ratio_p50": 0.083,
        "fee_ratio_p90": 0.091,
        "deterministic_fee_ratio": null,
        "p_hit": 0.94,
        "friction_flags": ["LOW_SPEND_NO_ROI_GUARDRAIL"]
      },
      {
        "action_type": "SCALE",
        "feasible": false,
        "rem_spend_lo": null,
        "rem_spend_hi": null,
        "recommended_rem_spend": null,
        "daily_spend_avg": null,
        "req_plat_roi": null,
        "fee_ratio_p10": null,
        "fee_ratio_p50": null,
        "fee_ratio_p90": null,
        "deterministic_fee_ratio": null,
        "p_hit": null,
        "friction_flags": ["EXCEEDS_SEARCH_CAP"]
      }
    ]
  },
  "q4_pivot": {
    "triggered": false,
    "trigger_mode": "OPTIONAL_IF_ABANDON_RATIO",
    "blocked_reason": null,
    "approved_budget_cap": 608.37,
    "primary_scenario": "mid",
    "projections_by_scenario": {
      "lo":  { "gmv_p10": 48200.0, "gmv_p50": 51400.0, "gmv_p90": 54600.0, "fee_ratio_p50": 0.088, "gmv_deterministic": null, "fee_ratio_deterministic": null },
      "mid": { "gmv_p10": 47100.0, "gmv_p50": 50200.0, "gmv_p90": 53400.0, "fee_ratio_p50": 0.090, "gmv_deterministic": null, "fee_ratio_deterministic": null },
      "hi":  { "gmv_p10": 45900.0, "gmv_p50": 49000.0, "gmv_p90": 52100.0, "fee_ratio_p50": 0.092, "gmv_deterministic": null, "fee_ratio_deterministic": null }
    },
    "target_gmv_progress_mid": 1.004,
    "daily_allocation_plan": [
      { "date": "2025-12-21", "psi": 1.03, "spend": 56.85 }
    ]
  },
  "audit_trace": {
    "spec_version": "1.6",
    "bootstrap_seed": 42,
    "bootstrap_B": 2000,
    "block_length_L": 2,
    "wls_half_life_days": 14,
    "mbb_weighting": "DECAY_BLOCK_WEIGHTED_CENTERED",
    "mbb_residual_mean_after_centering": 0.0,
    "mbb_n_eff": 15.2,
    "mbb_n_eff_np": 10.6,
    "mbb_dof_scale": 1.116,
    "mbb_hist_level_length": 11,
    "non_promo_days_used": 14,
    "promo_days_used": 6,
    "promo_multiplier_used": 1.05,
    "promo_multiplier_source": "SPEND_CONTROLLED_WLS",
    "wls_slope_raw": 6.60,
    "wls_slope_clipped": 6.60,
    "slope_max_cap": 8.07,
    "scenario_multipliers": { "lo": 0.6, "mid": 0.8, "hi": 1.0 }
  }
}
```

**关键契约不变量（代码强校验）**：
- **L0 态（含 $\hat{b}_1 \le 0$ 降级）**：`is_deterministic_l0 = true`，所有 `p_hit` 与 `p10/p50/p90` 字段严格为 `null`，改由 `deterministic_*` 与 `l0_common_feasible` 承载；若由 $\hat{b}_1 \le 0$ 降级，`l0_reason = "NON_POSITIVE_SLOPE"`，`l0_slider_reference = {"g_bar_w": ..., "s_bar_w": ..., "m_range": [0, m_max]}`，初始默认单点 `(g_bar_w, 0)` 使扩投带 `SCALE_BLOCKED_ZERO_SLOPE`、Q4 带 `blocked_reason = "ZERO_MARGINAL_RETURN"`。
- **未确认预算态**：`budget_confirmed = false` 时 `scale_locked_by_unconfirmed_budget = true`，`q4_pivot.blocked_reason = "BUDGET_UNCONFIRMED_OR_ZERO"` 且 `daily_allocation_plan = []`。
- **零分母安全**：当 $G_{\text{obs}} + G_{\text{rem}} = 0$ 时，`fee_ratio` 返回 `null`（分子为 0）或 `Infinity`（序列化为 `"INF"`，分子 $> 0$），且不产生 `NaN`。

---

## 4. 可扩展性接口设计（多国 / 多渠道 / API 演进）

1. **数据源抽象协议（`DataSourceAdapter`）**：
   - 统一输出 `RawCanonicalTable`（支持合并多份历史表，如“纯经营侧历史月 + 近期双侧表”）与 `IngestAudit`（缺失列、Tier 3 跳过记录）。
   - **`ExcelCsvAdapter`**：自动识别列头或经前端列映射向导对齐任意用户表格，显式拒绝读取 Tier 3 原型表，保留历史纯经营月原始本币行供 L2 星期回归。
   - **`TikTokApiAdapter`（预留）**：对接 `Shop Analytics OpenAPI` 与 `TikTok Ads Report API`；API 统一币种模式下 `fx_calibrator` 自动切换为 $e_t \equiv 1.0$。
2. **多渠道支出扩展位**：`preprocess.py` 始终按 $S_t = S_{\text{ad},t} + S_{\text{other\_ad},t}$ 汇总，预留 `AATM` 或其他渠道列，无需改动 Q1–Q4 公式。
3. **可插拔大促日历与国家预设**：`data/promo_presets/` 提供多国大促模板，支持用户上传自定义 CSV 覆盖；未提供时自动降级为全平销日（`is_promo = 0`）。
4. **可选财务结算汇率覆盖与 API 双币种兼容设计（需求储备 / Roadmap）**：
   - **需求背景与 `fallback_fx_rate` 的区分**：现有 `fallback_fx_rate`（`e_user`）仅在当月高信度双侧行 `< 3` 天且无上月有效汇率时兜底触发；当公司财务月末结算严格按财务部固定月结汇率（而非平台订单统计汇率）核算时，需独立的强制覆盖入口，且**必须由后端内核执行**（严禁前端二次换算，恪守 SSOT 红线）。
   - **拟扩展接口（100% 向后兼容，默认关闭）**：
     - `StorePolicyConfig.settlement_fx_override: Optional[PosFiniteFloat] = None`（默认 `None` 保持自动平台校准）；
     - `FxMethod` 扩展 `"USER_SETTLEMENT_OVERRIDE"`；
     - `src/engine/fx_calibrator.py` 异币种路径优先检查 `settlement_fx_override`；
     - 前端策略条提供可选覆盖输入项（同币种模式下自动隐藏）；保留费比展示精度由 1 位小数对齐至 2 位小数（如财务对账视图）的可选项。
   - **未来 `TikTokApiAdapter` 双币种模式兼容性（零数据缺失）**：
     - **模式 A（统一计价币种，如 `currency=USD`）**：输出 `local_currency == ad_currency`，内核自动命中 `SAME_CURRENCY`（$e_t \equiv 1.0$），跳过汇率计算且不缺失任何业务字段，前端隐藏财务汇率覆盖框；
     - **模式 B（本币经营侧 + 财务月结汇率，如 `currency=LOCAL`）**：保留原始本币 `gmv_local`，运营填了 `settlement_fx_override` 则走财务汇率、留空则走平台双侧中位数校准，避免 GMV 在平台侧提前换算后无法还原财务口径。

---

## 5. 双语交互式决策前端与公开演示部署架构

### 5.1 面向运营的 4 步决策引导流
顶部常驻**店铺配置与情景控制条**（决策日期 $\tau$、目标费比 $\rho^*$、月度预算软额度 $B_{\text{quota}}$、剩余审批额度 $S_{\text{cap}}$、回退即期汇率 $e_{\text{user}}$（仅回退触发时展开）、能力等级徽章 `L0/L1/L2`、语言切换 `EN / 中文`、脱敏演示开关）：

1. **Step 1（Q1 看清现状）**：双口径桥接拆解卡（平台 ROI $\to$ 补贴因子 $\hat{s}$ & 归因占比 $\hat{a}$ $\to$ 公司费比 $\rho$；Tier 2 缺失时显示成对覆盖天数 $|\mathcal{P}_\tau|/\tau$）+ 现状延续预测图（L1/L2 显示 $[P_{10}, P_{50}, P_{90}]$ 扇形包络；L0 显示确定性区间并标注“无概率区间”）。
2. **Step 2（Q2 能不能救）**：三态判定横幅（绿：`Feasible` / 琥珀：`Borderline` / 红：`Infeasible`），并排展示**低斜率（高自然流）/ 基准 / 高斜率（低自然流）**三档达标概率条（L0 显示跨情景交集判定结果，当触发 $\hat{b}_1 \le 0$ 降级时内嵌 `L0SliderPanel` 供运营手动调参）。
3. **Step 3（Q3 能救，怎么投）**：若 `status_quo_feasible = true` 顶部展示“维持现状即可达标”徽章；下方三列等高动作卡（**Stop 停投 / Throttle 缩投 / Scale 扩投**），统一展示可行消耗区间 `[lo, hi]`、中点推荐消耗与日均预算；缩投卡标注“低消耗段无平台 ROI 约束”；扩投卡展示所需平台 ROI 及软约束/门禁提示（超额审批、ROI 上跳 >20%、未录入额度锁定或 $m=0$ 拦截）。
4. **Step 4（Q4 救不了，怎么转）**：Q2 为 `Infeasible` 时自动高亮展开；若命中 `blocked_reason` 则直接引导录入审批额度 $S_{\text{cap}}$ 或提示“模型无法支持冲 GMV 收益判断”；通过门禁后展示按 $\psi_t$ 倾斜的日度分配图及三档情景 GMV/费比包络（基准 `mid` 为主值，附 $G^*$ 达成进度）。
5. **诚实评估抽屉（Evidence Drawer）**：展示**同条件滚动回测**（统一输入 $\{S_t^{\text{actual}}\}$ 的 `Baseline 0 / Baseline 1 / Proposed L1 & L2` 误差曲线与 MAE/RMSE，单独标注 L0 触发原点，明示单店单月案例验证边界）。

### 5.2 技术栈选型与双模式部署
- **后端内核与 API**：`Python 3.11+` + `Pydantic v2` + `NumPy / Pandas` + `FastAPI`（纯 NumPy 向量化执行 2,000 次加权 MBB，单次全快照重算 `< 50ms`，无需重型 ML 框架）。
- **前端界面**：`React 18` + `TypeScript` + `Tailwind CSS` + `Recharts`（或 `ECharts`）+ `i18next`（默认 `en`，一键切换 `zh`）。
- **双模式部署**：实战模式（Vercel + FastAPI 容器/云服务，支持实时上传）；公开演示离线回退模式（加载 CI 预生成的脱敏 `DecisionSnapshot` 矩阵，保证静态托管零冷启动秒开）。

---

## 6. 自动化测试与 CI 质量门禁

本项目实行**双层测试治理**（详见 [DEV_TEST_PROTOCOL.md](DEV_TEST_PROTOCOL.md) v1.0 冻结版）：
- **层 1（黑盒裁判层）**：`tests/test_invariants.py`、`tests/test_fx_and_contract.py`、`tests/test_backtest_no_leakage.py` 仅依赖 `src/schemas/` 与 4 个冻结对外入口（Ports），严禁开发期弱化或改写。
- **层 2（白盒单测层）**：`tests/unit/` 覆盖边界 Schema 校验与各内核模块原语/数值稳定性，随模块开发同步编写与维护。

| 测试模块 | 核心断言内容（直接对应 `MATH_SPEC.md` v1.7 §6） | 保障红线 |
|---|---|---|
| `test_invariants.py` | ① 全金额缩放 $c \in \{0.01, 3.7, 1000\}$ 比率/概率/判定误差 `< 1e-9`；② 多币种（`VND`/`THB`/`IDR`/`USD`）输出等价；③ 大促日 $\psi_t \neq 1$ 三档现状严格锚定 $\bar{G}_w \cdot \psi_t$；④ 加权中心化 MBB 满足 $|\mathbb{E}_{\text{MBB}}[\tilde{r}]| < 10^{-12}$ 且 $\hat{P}_{\text{hit}}(S)$ 全局单调；⑤ Q2 互斥完备与 Q2–Q3 非空一致性；⑥ 零总 GMV（$G_{\text{obs}}+G_{\text{rem}}=0$）无除零/NaN 且 Layer 1/2 一致；⑦ 强自然流店扩投护栏 $\max(\overline{\text{ROI}}_{\max}, \text{ROI}_{\mathcal{H}_\tau}^{\text{plat}})$ 不误杀 | 脱敏不变性、多币种泛用性、数学严格自洽、单一事实源零矛盾 |
| `test_fx_and_contract.py` | ① 拒绝读取 Tier 3 原型表；② 因果冷启动精确复现 `2025-08-01`–`08-11` 且零未来泄漏；③ `attr_share < 0.20` 离群日不拉爆汇率；④ 接入 8–11 月纯经营侧历史月时 L2 本币星期回归零 `NaN`；⑤ 未配 $B_{\text{quota}}/S_{\text{cap}}$ 时默认上界取 $S_{\text{rem}}^{\text{sq}}$ 且锁定扩投/Q4；⑥ 合成无大促数据精确还原 $\hat{b}_1$ 与 $\hat{\psi}_{\text{promo}}=1.0$；⑦ $\hat{b}_1 \le 0$ 降级单点 $\Omega_{\text{L0}}=\{(\bar{G}_w,0)\}$ 且拦截扩投/Q4；⑧ L0 跨情景交集为空时判 `BORDERLINE` | 洁净室反污染、零崩溃边界、业务常识护栏 |
| `test_backtest_no_leakage.py` | ① 截断点 $\tau$ 严禁访问 `date > tau`（含冷启动、汇率、L2 星期因子、WLS、大促因子与 MBB）；② `B0/B1/Proposed` 同条件输入同一 $\{S_t^{\text{actual}}\}$；③ 触发 L0 的原点单列标注且三模型严格在同一批非 L0 原点上统计 MAE/RMSE | 学术诚实、零未来泄漏、公平消融基准 |

---

## 7. 洁净室文档闭环、变更记录与实施路线

当前全部上游规格已完整冻结对齐：
`BUSINESS_BRIEF.md`（v0.4）→ `PROBLEM_CHARTER_v0.1.md`（v0.1）→ `DATA_CONTRACT.md`（v1.4 冻结）→ `EDA_IDENTIFIABILITY_AUDIT.md`（v1.1）→ `MATH_SPEC.md`（v1.7 冻结）→ `ARCHITECTURE.md`（v2.6 冻结）→ `DEV_TEST_PROTOCOL.md`（v1.0 冻结）。

| 版本 | 日期 | 变更说明 | 对齐规格版本 |
|---|---|---|---|
| v1.0 | 2026-12-25 | 初版工程架构与 `DecisionSnapshot` 设计 | `DATA_CONTRACT.md` v1.1、`MATH_SPEC.md` v1.0 |
| v2.0 | 2026-12-25 | 全面对齐 v1.5 冻结规格：将因果冷启动与无泄漏汇率收归 `engine/` 防泄漏；明确 6 步无环计算 DAG（含 $\hat{b}_1 \le 0$ 降级路径）；补全 `EvaluateRequest` 契约；重写 `DecisionSnapshot`（去“乐观/保守”改按斜率 `lo/mid/hi`、补 L0 确定性与交集字段、补 `paired_coverage`/`budget_state`/`roi_guard_cap`/`status_quo_feasible`、去缩投 ROI 字段、补 Q4 三档包络与双阻断门禁）；升级前端引导流与 3 套 pytest 质量门禁 | `DATA_CONTRACT.md` v1.4、`MATH_SPEC.md` v1.5 |
| v2.1 | 2026-12-25 | 定稿并转正 `src/schemas/`（新增 `exceptions.py`、`backtest.py`）与 `docs/DEV_TEST_PROTOCOL.md` v1.0；在 `EvaluateRequest` 中补齐 `monthly_budget_quota_ratio`、币种集合约束与 L0 `ad_currency` 计价约定；纳入 `tests/unit/` 双层测试治理规范 | `DATA_CONTRACT.md` v1.4、`MATH_SPEC.md` v1.5、`DEV_TEST_PROTOCOL.md` v1.0 |
| v2.2 | 2026-12-27 | 补齐仓库目录树：新增脱敏公开评审目录 `docs/validation/STRESS_TEST_AUDIT_RESPONSE.md`、`scripts/generate_demo_artifacts.py`，并显式标注 gitignore 的本地隐私隔离目录（`源数据/`、`docs/validation/internal/`、`scripts/internal/`、`reports/`）；`MATH_SPEC` 仍保持 `v1.5` | `DATA_CONTRACT.md` v1.4、`MATH_SPEC.md` v1.5、`DEV_TEST_PROTOCOL.md` v1.0 |
| **v2.3** | 2026-12-27 | 同步升级至 `MATH_SPEC.md` v1.6（两分量加权中心化 MBB + Safeguard ①/②）；在 `AuditTrace` 中追加 4 个可选向后兼容字段（`mbb_n_eff`、`mbb_n_eff_np`、`mbb_dof_scale`、`mbb_hist_level_length`），默认 `spec_version = "1.6"` | `DATA_CONTRACT.md` v1.4、`MATH_SPEC.md` v1.6、`DEV_TEST_PROTOCOL.md` v1.0 |
| **v2.4** | 2026-12-27 | Milestone C 接口与前端结构定稿：扩展仓库目录树新增 `src/api/schemas.py`、`web/public/demo/`、`web/src/types/`、`web/src/services/` 与 `tests/unit/test_api.py`；适配器补齐上传预清洗（F14–F16）与 `load_csv`，FastAPI 薄层补齐 `/health` 与 `/promo-presets/{preset_name}` | `DATA_CONTRACT.md` v1.4、`MATH_SPEC.md` v1.6、`DEV_TEST_PROTOCOL.md` v1.0 |
| **v2.5** | 2026-12-29 | 同步仓库目录树至单视图五卡 Bento 前端与月末确定性汇总（新增 `docs/FRONTEND_SPEC.md`、`src/engine/month_end.py`、`/month-end-summary`、`storeStorage.ts`、`tests/unit/test_month_end.py` 及新版 Bento/图表组件）；§4 新增可选财务结算汇率覆盖（`settlement_fx_override`）与未来 `TikTokApiAdapter` 双币种模式兼容 Roadmap | `DATA_CONTRACT.md` v1.4、`MATH_SPEC.md` v1.6、`DEV_TEST_PROTOCOL.md` v1.0 |
| **v2.6** | 2026-12-30 | 同步上游规格引用至 `MATH_SPEC.md` v1.7；统一公开演示脱敏表述（`Evidence Drawer` / `公开演示`） | `DATA_CONTRACT.md` v1.4、`MATH_SPEC.md` v1.7、`DEV_TEST_PROTOCOL.md` v1.0 |

**工程实施路线**：
1. **Milestone A（契约 + 纯数学内核 + 单元测试）**：实现 `src/schemas/`、`src/adapters/excel_csv_adapter.py` 与 `src/engine/` 全部 6 模块，跑通 `tests/test_invariants.py` 与 `tests/test_fx_and_contract.py`。
2. **Milestone B（无泄漏条件回测 + 脱敏演示集）**：实现 `src/evaluation/` 并在 8–1 月实测数据上跑通 `test_backtest_no_leakage.py`，生成脱敏演示集与离线快照矩阵。
3. **Milestone C（FastAPI 薄接口 + 双语交互式前端）**：封装 `/validate`、`/evaluate`、`/backtest`、`/demo` 并构建默认英文（支持中文切换）的 Q1–Q4 引导式前端与双模式部署。
