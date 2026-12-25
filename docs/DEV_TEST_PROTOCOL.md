# DEV_TEST_PROTOCOL.md — 开发与测试协同治理规则（v1.0 冻结版）

> **状态**：v1.0 冻结版（开发端与测试端协同定稿）  
> **生效时机**：即时生效；`src/schemas/` 与本协议共同构成唯一代码级与治理级边界契约  
> **上游依据**：`DATA_CONTRACT.md` (v1.4)、`MATH_SPEC.md` (v1.7)、`ARCHITECTURE.md` (v2.6)

---

## 1. 权威层级与唯一事实源

```text
docs/ 冻结规格（业务 / 数据 / 数学 / 架构 + 本协议）
   └──► src/schemas/（唯一代码级边界契约，零算法逻辑）
           ├──► tests/ 冻结黑盒裁判层（建模前锁定，只测行为与不变量）
           └──► src/ 实现 + tests/unit/ 开发期白盒单测（随模块编写，定位 bug）
```

- **禁止反推契约**：开发端与测试端共同依赖 `src/schemas/`，绝不通过阅读测试代码反推表结构。

---

## 2. 数据架构边界（Schema-First，兼顾全阶段开发）

| 层级 | 归属与规则 | 设计目的 |
|---|---|---|
| **外部边界层**<br>`src/schemas/` | **强冻结（Pydantic v2）**：仅包含对外输入/输出模型（`RawCanonicalTable`、`StorePolicyConfig`、`EvaluateRequest`、`DecisionSnapshot`、`IngestAudit`、`BacktestReport`）与共享领域异常（`exceptions.py`） | 一次性打通 Milestone A（内核）、B（回测）、C（FastAPI + React + 静态公开演示离线 JSON），零二次转换 |
| **内部实现层**<br>`src/engine/` 内部状态 | **完全自由（不冻结）**：开发端可自由使用 NumPy 数组、轻量 `dataclass` 或函数拆分实现 6 步 DAG | 满足 `< 50ms` 向量化性能要求，避免为迁就测试或 Pydantic 逐行校验产生胶水代码 |

### 红线约束（均已在 `src/schemas/` 中由 Pydantic v2 强校验强制落地）
1. **零 $\tau$ 污染与严禁未声明字段**：全模块所有模型统一启用 `ConfigDict(extra="forbid")`。`CanonicalDailyRow` 严禁包含任何依赖决策时点 $\tau$ 的衍生字段（如 `is_cold_start`、`fx_local_per_ad`）。
2. **有限浮点与零 `NaN` / `inf`**：所有数值字段统一使用 `FiniteFloat` / `NonNegFiniteFloat` / `PosFiniteFloat` / `UnitIntervalFloat`（均设置 `allow_inf_nan=False`），杜绝原始 `float("nan")`、`float("inf")` 或 `float("-inf")` 穿透边界；零分母正分子费比统一通过 `FeeRatioValue = Union[NonNegFiniteFloat, Literal["INF"]]` 序列化为字符串 `"INF"`。
3. **L0 零概率不变量**：`DecisionSnapshot` 通过 `@model_validator` 强制校验 `(capability_tier == "L0") == is_deterministic_l0`，且当 `is_deterministic_l0=True` 时，Q1/Q2/Q3/Q4 中全部概率与分位数预测字段（`p_hit`、`p_hit_soft_base`、`p_hit_all_by_scenario`、`best_p_hit_all`、`active_threshold_theta`、`fee_ratio_p10/p50/p90`、`gmv_p10/p50/p90`）必须严格为 `None`。
4. **币种规范化与子集校验**：`CurrencyCode` 自动执行 `strip().upper()`；`StorePolicyConfig` 中的 `target_gmv_currency` 与 `budget_currency`（非 `None` 时）必须属于 `{local_currency, ad_currency}`。
5. **决策日期剩余天数约束**：`SnapshotMeta.remaining_days >= 1`；当 `decision_date` 导致当月剩余天数 $H = T - \tau < 1$ 或其他非法情况时，内核抛出 `InvalidDecisionDateError`。

---

## 3. 双层测试治理规则

| 测试层 | 编写时机 | 目录 | 依赖边界 | 核心职责与权限 |
|---|---|---|---|---|
| **层 1：黑盒裁判层**<br>（验收门禁） | 建模前冻结 | `tests/test_invariants.py`<br>`tests/test_fx_and_contract.py`<br>`tests/test_backtest_no_leakage.py` | **仅依赖** `src/schemas/` 与第 4 节冻结对外入口 | 守护缩放/多币种不变性、大促锚定、零未来泄漏、Tier 3 隔离、边界降级与公平回测。**开发期间严禁为跑通模型而弱化、删除或改写断言** |
| **层 2：白盒单测层**<br>（排错工具） | 建模中同步编写 | `tests/unit/` | 开发端自行设计的真实内部函数 | 验证边界 Schema 约束、纯数学原语与数值稳定性（见下方白盒测试规划表） |

### 白盒单测规划表（`tests/unit/`）

| 测试文件 | 覆盖模块 | 核心验证点 |
|---|---|---|
| `tests/unit/test_schemas.py` | `src/schemas/` | `extra="forbid"`、有限浮点与 `"INF"`、币种规范化、L0 零概率与层级一致性、`slope_multipliers` 排序与枚举约束、`BacktestReport` 与 3 个领域异常 |
| `tests/unit/test_preprocess.py` | `src/engine/preprocess.py` | 因果冷启动逐日边界（连续 3 日正 GMV 之前）、`G_eff` 退货口径切换、多渠道支出加总 |
| `tests/unit/test_fx_calibrator.py` | `src/engine/fx_calibrator.py` | 同币种恒等、抗离群中位数校准、前月/用户回退与 `FxCalibrationError` |
| `tests/unit/test_router.py` | `src/engine/router.py` | $W_\tau / W_\tau^{\text{np}} / W_\tau^{\text{p}}$ 划分、$G_{\text{ref}}$ 归一化与 MECE 路由（`L0 → L2 → L1`） |
| `tests/unit/test_estimator.py` | `src/engine/estimator.py` | 本币 L2 星期回归、非大促 WLS、$\hat{b}_1 \le 0$ 降级、加权控消耗 $\hat{\psi}_{\text{promo}}$、加权中心化 MBB 与单调性曲线 |
| `tests/unit/test_accounting.py` | `src/engine/accounting.py` | 成对掩码 $P_\tau$ 聚合、三态预算边界、零分母规则、主不等式四域、扩投段 `ROI_guard` 护栏 |
| `tests/unit/test_solver_and_adapters.py` | `src/engine/solver.py`、`src/adapters/` | Q1–Q4 级联求解、单点 L0 展开 `lo=mid=hi`、Tier 3 拒绝、`anonymize_policy` 不缩放比率字段、`InvalidDecisionDateError` |

---

## 4. 冻结对外入口与领域异常（Ports & Exceptions）

除 `src/schemas/` 数据模型外，黑盒裁判层仅调用以下 4 个最小稳定入口并捕获共享领域异常，不绑定 `engine/` 任何内部子函数签名：

| 模块 | 冻结公开入口 / 异常 | 职责 |
|---|---|---|
| `src/schemas/exceptions.py`<br>（同时自 `src/schemas` 重导出） | `Tier3SheetForbiddenError(ValueError)`<br>`FxCalibrationError(ValueError)`<br>`InvalidDecisionDateError(ValueError)` | ① 拒绝读取 Tier 3 原型表；② 汇率校准无有效前月/用户回退率时报错；③ `decision_date` 导致当月剩余天数 $H = T - \tau < 1$ 或非法时报错 |
| `src/adapters/excel_csv_adapter.py` | `TIER3_FORBIDDEN_SHEETS`、`Tier3SheetForbiddenError`<br>`ExcelCsvAdapter.load_excel(...) -> tuple[RawCanonicalTable, IngestAudit]`<br>`ExcelCsvAdapter.load_promo_calendar(csv_path) -> dict[date, int]`<br>`ExcelCsvAdapter.merge_tables(tables, promo_calendar=None) -> RawCanonicalTable` | 多表接入、拒绝 Tier 3 原型表、合并大促日历（忽略空 `spend_lo/hi`） |
| `src/adapters/anonymizer.py` | `anonymize_table(table, scale_factor, store_alias=...) -> RawCanonicalTable`<br>`anonymize_policy(policy, scale_factor, store_alias=...) -> StorePolicyConfig` | 公开演示脱敏与等比例缩放（不缩放比率字段如 `monthly_budget_quota_ratio` 与无量纲斜率 `m`） |
| `src/engine/solver.py` | `evaluate(table: RawCanonicalTable, request: EvaluateRequest) -> DecisionSnapshot` | 决策内核唯一对外计算入口（SSOT） |
| `src/evaluation/rolling_backtest.py` | `run_conditional_rolling_backtest(table, policy, year, month, origins=[7,10,14,18,21,25], overrides=None) -> BacktestReport` | 零泄漏同条件滚动回测（含 Baseline 0/1 与 L0 原点隔离） |

---

## 5. 审查决议与契约定稿记录（全部 4 项均已闭环）

| 审查项 | 定稿决议 |
|---|---|
| **1. `monthly_budget_quota_ratio`（字段完备性）** | **保留**，并固化 3 条规则：① 显式 `monthly_budget_quota` 优先级高于 `monthly_budget_quota_ratio`；② 缺少完整上一自然月时退化为未配置 $B_{\text{quota}}$ 状态；③ `anonymize_policy` **严禁缩放** `monthly_budget_quota_ratio`（无量纲比率）。 |
| **2. 容差、排序与决策日边界（校验宽松度）** | ① `CanonicalDailyRow` 保留 `gr_local + 1e-6 >= gmv_local` 浮点容差；接受纯经营侧历史月（`spend_ad=None`）与 Tier 2 缺失尾行。② `RawCanonicalTable` 强制日期唯一，允许未排序输入，由适配器/内核内部按日期排序。③ `SnapshotMeta.remaining_days >= 1`；若 $H = T - \tau < 1$ 则抛出 `InvalidDecisionDateError`。 |
| **3. 严格字面量枚举与币种约定（枚举与单位）** | ① 补全并冻结全部核心 `Literal` 枚举：`FrictionFlag`、`Q2ReasonCode`、`Q4TriggerMode`、`FxMethod`、`L0Reason`、`Q4BlockedReason`、`PromoSource`。② `L0ScenarioPoint.g0` 与 `ScenarioOverrides.l0_reference_daily_spend` 统一以引擎币种 **`ad_currency`** 计价（脱敏时等比例缩放）；`m` 为无量纲斜率（不缩放）。③ `slope_multipliers` 校验恰好含 `{"lo", "mid", "hi"}` 且满足 `0.0 < lo <= mid <= hi <= 1.0`。④ 单点 L0 场景在 `Q2Feasibility.master_regime_by_scenario` 中展开为 `lo = mid = hi`。 |
| **4. Milestone B/C 适配（`BacktestReport` 增强）** | `BacktestReport` 新增 `display_currency` 与 `is_anonymized_demo`；`OriginBacktestResult` 新增 `l0_reason` 并将全部费比字段升级为 `Optional[FeeRatioValue]`（支持 `"INF"`、拒绝 `NaN`/`float("inf")`），可直接由 FastAPI 与前端 Evidence Drawer 消费。 |

### 后续变更控制
1. 建模期间若确实发现边界契约存在规范性遗漏，须先提交变更说明（不得绕过门禁私自修改黑盒测试），经确认后同步更新 `docs/` + `src/schemas/` + `tests/`。
