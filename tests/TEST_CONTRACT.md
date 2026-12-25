# TEST_CONTRACT.md — 黑盒裁判测试清单与规格追踪矩阵（v2.0 冻结版）

> **治理规则与唯一代码契约**：见 `docs/DEV_TEST_PROTOCOL.md`（v1.0 冻结版）与 `src/schemas/`（本文档不再重复定义字段与枚举）。  
> **裁判层红线**：本目录根路径下 3 份黑盒测试在建模前已冻结，**严禁在建模期间为跑通代码而弱化、删除或改写断言**；开发期白盒单元测试统一放至 `tests/unit/`。

---

## 1. 依赖边界（严格纯黑盒）

本套裁判测试仅允许导入 `src.schemas`（含领域异常）及以下 4 个冻结对外入口：
- `src.adapters.excel_csv_adapter`（`ExcelCsvAdapter`, `TIER3_FORBIDDEN_SHEETS`）
- `src.adapters.anonymizer`（`anonymize_table`, `anonymize_policy`）
- `src.engine.solver`（`evaluate`）
- `src.evaluation.rolling_backtest`（`run_conditional_rolling_backtest`）

---

## 2. 规格条款到黑盒用例追踪矩阵

| 测试文件 | 覆盖测试函数（27 项 / 48 参数化用例） | 对应规格条款 |
|---|---|---|
| `tests/test_invariants.py` | 缩放不变性（L0/L1/L2 × 3 尺度，含 `monthly_budget_quota_ratio` 不缩放）；多币种等价（VND/THB/IDR/USD）；大促日质心锚定与低/高消耗方向；加权中心化 MBB 零均值与搜索上限单调性；主不等式四域（A/B/C1/C2）；零总 GMV 防除零/NaN 与 $S=0$ 排除；Q2 互斥完备与 Q2–Q3 非空一致性；强自然流护栏不误杀；确定性复现、乱序行不变性、`InvalidDecisionDateError`（$H=0$）与 Q3/Q4 语义 | `MATH_SPEC.md` §1, §3, §4.2, §4.3, §5, §6；`DEV_TEST_PROTOCOL.md` §2, §5 |
| `tests/test_fx_and_contract.py` | Tier 3 脏表拒绝与自动跳过审计；禁止 $\tau$ 衍生字段；因果冷启动（连续 3 日正 GMV 之前、孤立单日排除、零泄漏、量纲无关）；实测 12/1 月汇率校准（排除 `01/01` 离群点）与三级回退链/`FxCalibrationError`；L2 纯经营历史月零 `NaN` 与月固定效应吸收汇差；配置币种折算与 `monthly_budget_quota_ratio` 优先级/降级；三态预算边界；无噪声/混淆大促下精确还原 $\hat{b}_1$ 与控消耗 $\hat{\psi}_{\text{promo}}$；$\hat{b}_1 \le 0$ 降级单点 L0 拦截扩投/Q4；L0 跨情景交集判定（`FEASIBLE`/`BORDERLINE`/`INFEASIBLE`）；Tier 2 成对掩码 $\mathcal{P}_\tau$、多渠道加总与退货开关 | `DATA_CONTRACT.md` §1–§3；`MATH_SPEC.md` §2, §3.1, §4.1, §4.2, §5；`DEV_TEST_PROTOCOL.md` §5 |
| `tests/test_backtest_no_leakage.py` | 6 个截断点下 $t > \tau$ 极端投毒零未来泄漏；未来观测截断一致性；同条件 $\{S_t^{\text{actual}}\}$、B0/B1 闭式公式与 L0 原点隔离（同非 L0 评估集 MAE/RMSE）；无噪声线性月精确恢复；实测 8–12 月端到端滚动回测契约 | `MATH_SPEC.md` §2.2, §2.4, §4.1, §6（含 R4）；`ARCHITECTURE.md` §1, §6 |

---

## 3. 运行方式

```bash
# 运行冻结黑盒裁判层（仅根目录下 3 份文件）
pytest tests/test_invariants.py tests/test_fx_and_contract.py tests/test_backtest_no_leakage.py -q

# 运行全部测试（含开发期新增的 tests/unit/）
pytest -q
```
