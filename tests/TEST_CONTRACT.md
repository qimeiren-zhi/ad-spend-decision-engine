# TEST_CONTRACT.md — 建模前冻结测试用例接口契约

> **文档目的**：在正式编写 `src/` 计算内核与适配器代码**之前**，冻结全部测试目标模块的公开接口、常量枚举与断言标准，确保测试套件与建模实现时间分离、评估结果客观公允（TDD / Clean-Room Acceptance Gate）。  
> **上游冻结依据**：`BUSINESS_BRIEF.md` (v0.4)、`PROBLEM_CHARTER_v0.1.md` (v0.1)、`DATA_CONTRACT.md` (v1.4)、`EDA_IDENTIFIABILITY_AUDIT.md` (v1.1)、`MATH_SPEC.md` (v1.5)、`ARCHITECTURE.md` (v2.0)。  
> **红线规则**：进入 Milestone A/B 编码后，**严禁为了跑通测试而弱化或删除本测试集中的任何数学不变量、零泄漏断言或边界判定**；仅允许在需求规格正式升级时同步修订。

---

## 1. 测试文件分布与职责映射

| 测试文件 | 对应 `ARCHITECTURE.md` §6 模块 | 覆盖规格条款 |
|---|---|---|
| `tests/conftest.py` | 公共夹具与确定性合成数据工厂 | 全规格数据构造、多币种变换与实测源数据路径 |
| `tests/test_invariants.py` | 数学不变量与单一事实源门禁 | `MATH_SPEC.md` §1, §3, §4.2, §4.3, §5, §6 |
| `tests/test_fx_and_contract.py` | 数据契约、Tier 3 隔离、因果冷启动、汇率校准与降级边界 | `DATA_CONTRACT.md` §1–§3、`MATH_SPEC.md` §2, §3.1, §4.1, §4.2, §5 |
| `tests/test_backtest_no_leakage.py` | 零未来泄漏、同条件滚动回测与 L0 原点隔离 | `MATH_SPEC.md` §2.2, §2.4, §4.1, §6、`ARCHITECTURE.md` §1, §6 |

---

## 2. 冻结公开接口签名（`src/` 必须严格对齐）

### 2.1 数据契约与快照模型（`src/schemas/`）
- **`src/schemas/data_contract.py`**
  - `CanonicalDailyRow`: `date`, `gmv_local`, `gr_local=None`, `refund_local=None`, `spend_ad=None`, `spend_other_ad=0.0`, `ad_gr_ad=None`, `attr_share=None`, `is_promo=0`  
    *(严禁包含 `is_cold_start` 或 `fx_local_per_ad` 等依赖 $\tau$ 的衍生字段)*
  - `RawCanonicalTable`: `store_id`, `local_currency`, `ad_currency`, `rows: list[CanonicalDailyRow]`
  - `StorePolicyConfig`: `store_id`, `local_currency`, `ad_currency`, `target_fee_ratio`, `target_gmv_ref=None`, `target_gmv_currency=None`, `monthly_budget_quota=None`, `monthly_budget_quota_ratio=None`, `remaining_approved_cap=None`, `budget_currency=None`, `fallback_fx_rate=None`, `platform_roi_cap=20.0`, `deduct_refund_in_gmv=False`
  - `L0ScenarioPoint`: `g0: float`, `m: float`
  - `ScenarioOverrides`: `promo_multiplier=None`, `slope_multipliers=None`, `l0_manual_scenarios=None`, `l0_reference_daily_spend=None`
  - `EvaluateRequest`: `decision_date: date`, `policy: StorePolicyConfig`, `overrides: ScenarioOverrides = ScenarioOverrides()`
- **`src/schemas/snapshot.py`**
  - `DecisionSnapshot`: 字段结构严格与 `ARCHITECTURE.md` v2.0 §3.2 JSON 契约一致（支持 `.model_dump()` 序列化且零 `NaN`；零分母正分子费比序列化为 `"INF"`）。

### 2.2 数据适配器与脱敏器（`src/adapters/`）
- **`src/adapters/excel_csv_adapter.py`**
  - `TIER3_FORBIDDEN_SHEETS = frozenset({"计算宽表", "输入 基础设置", "输出", "附录公司统计原表"})`
  - `class Tier3SheetForbiddenError(ValueError): ...`
  - `class IngestAudit`: 至少包含 `skipped_tier3_sheets: list[str]`, `rows_loaded: int`, `missing_optional_columns: list[str]`
  - `class ExcelCsvAdapter`:
    - `load_excel(file_path, sheet_name=None, store_id="Store_Raw", local_currency="VND", ad_currency="USD") -> tuple[RawCanonicalTable, IngestAudit]`
      - 显式请求 Tier 3 Sheet 时必须抛出 `Tier3SheetForbiddenError`；
      - 未指定 `sheet_name` 时自动识别合规原始数据 Sheet（如 `数据源` / `数据集日表`），自动跳过 Tier 3 Sheet 并记录至 `audit.skipped_tier3_sheets`。
    - `load_promo_calendar(csv_path) -> dict[date, int]`（忽略 `spend_lo`/`spend_hi`）
    - `merge_tables(tables: list[RawCanonicalTable], promo_calendar: dict[date, int] | None = None) -> RawCanonicalTable`
- **`src/adapters/anonymizer.py`**
  - `anonymize_table(table: RawCanonicalTable, scale_factor: float, store_alias: str = "Store_Alpha") -> RawCanonicalTable`
  - `anonymize_policy(policy: StorePolicyConfig, scale_factor: float, store_alias: str = "Store_Alpha") -> StorePolicyConfig`

### 2.3 纯数学决策内核（`src/engine/`）
- **`src/engine/preprocess.py`**
  - `compute_causal_cold_start(rows: list[CanonicalDailyRow], decision_date: date) -> dict[date, int]`
- **`src/engine/fx_calibrator.py`**
  - `class FxCalibrationError(ValueError): ...`
  - `calibrate_fx(rows: list[CanonicalDailyRow], decision_date: date, policy: StorePolicyConfig) -> FxCalibrationResult`
    - 结果字段：`rate_local_per_ad`, `method` (`"SAME_CURRENCY" | "ROBUST_MEDIAN_NATIVE" | "FALLBACK_PREV_MONTH" | "FALLBACK_USER_RATE"`), `valid_days_used`, `fallback_warning`
- **`src/engine/accounting.py`**
  - `solve_master_inequality(obs_spend: float, obs_gmv: float, g_org_rem: float, m_bar: float, target_fee_ratio: float, search_cap: float) -> MasterInequalityResult`
    - 结果字段：`regime: Literal["A", "B", "C1", "C2"]`, `delta0: float`, `feasible_interval: tuple[float, float] | None`, `exclude_zero: bool`
- **`src/engine/estimator.py`**
  - `fit_dow_factors_local(rows: list[CanonicalDailyRow], cold_start_map: dict[date, int], decision_date: date, deduct_refund: bool = False) -> dict[int, float]`（返回 `0..6` 星期因子，几何均值严格为 `1.0`）
  - `evaluate_mbb_p_hit_curve(table: RawCanonicalTable, request: EvaluateRequest, spend_grid: list[float]) -> dict[str, list[float]]`（在相同固定种子与同一套重抽样路径上，返回各情景 `lo/mid/hi` 在 `spend_grid` 上对应的 $\hat{P}_{\text{hit}}(S_{\text{rem}}; k)$，用于验证全局单调性与零分母边界一致性）
- **`src/engine/solver.py`**
  - `evaluate(table: RawCanonicalTable, request: EvaluateRequest) -> DecisionSnapshot`（单一事实源主入口）

### 2.4 诚实回测模块（`src/evaluation/`）
- **`src/evaluation/baselines.py`**
  - `predict_baseline0_fee_ratio(obs_spend: float, obs_gmv: float, obs_plat_roi: float | None, actual_rem_spend: float) -> float | None`
  - `predict_baseline1_fee_ratio(obs_spend: float, obs_gmv: float, obs_plat_roi: float | None, obs_kappa: float | None, actual_rem_spend: float) -> float | None`
- **`src/evaluation/rolling_backtest.py`**
  - `run_conditional_rolling_backtest(table: RawCanonicalTable, policy: StorePolicyConfig, year: int, month: int, origins: list[int] = [7, 10, 14, 18, 21, 25], overrides: ScenarioOverrides | None = None) -> BacktestReport`
    - `BacktestReport` 字段：
      - `origin_results: list[OriginBacktestResult]`（含 `tau_day`, `decision_date`, `capability_tier`, `is_l0_trigger`, `actual_rem_spend_series`, `actual_fee_ratio`, `b0_pred_fee_ratio`, `b1_pred_fee_ratio`, `proposed_pred_fee_ratio`, `b0_abs_error_pp`, `b1_abs_error_pp`, `proposed_abs_error_pp`）
      - `l0_trigger_origins: list[int]`
      - `evaluated_non_l0_origins: list[int]`
      - `summary: dict[str, BacktestMetricSummary]`（键 `"baseline0"`, `"baseline1"`, `"proposed"`，每项含 `mae_pp`, `rmse_pp`, `n_origins`）

---

## 3. 规范枚举与错误码约定

- **`meta.l0_reason`**：`"INSUFFICIENT_NON_PROMO_DAYS"` | `"ZERO_SPEND_VARIATION"` | `"NON_POSITIVE_SLOPE"` | `None`
- **`q3_actions.actions[*].friction_flags`**：
  - `"COLD_START_RISK_GT_5D"`（停投且剩余天数 $H > 5$）
  - `"LOW_SPEND_NO_ROI_GUARDRAIL"`（缩投可行时）
  - `"SCALE_BLOCKED_ZERO_SLOPE"`（扩投因全部情景 $m = 0$ 被门禁拦截）
  - `"SCALE_LOCKED_UNCONFIRMED_BUDGET"`（未确认预算锁定扩投）
  - `"EXCEEDS_SEARCH_CAP"`（扩投超出搜索上界或无可行扩投区间）
  - `"EXCEEDS_SOFT_BUDGET_APPROVAL_REQUIRED"`（扩投推荐消耗超过 $B_{\text{rem}}^{\text{soft}}$）
  - `"ROI_JUMP_GT_20PCT_RISK"`（扩投所需平台 ROI 超过 $1.20 \cdot \text{ROI}_{\mathcal{H}_\tau}^{\text{plat}}$）
- **`q4_pivot.blocked_reason`**：`None` | `"BUDGET_UNCONFIRMED_OR_ZERO"` | `"ZERO_MARGINAL_RETURN"`
- **`audit_trace.promo_multiplier_source`**：`"SPEND_CONTROLLED_WLS"` | `"DEFAULT_CONFIG"` | `"USER_OVERRIDE"`
