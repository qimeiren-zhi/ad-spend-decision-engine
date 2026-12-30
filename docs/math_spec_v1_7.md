# MATH_SPEC.md — 跨境电商费比决策项目技术建模规格（v1.7）

> **文档状态**：v1.7（在 v1.6 冻结版全部数学内核与两分量加权中心化 MBB 基础上，升级 §5 Q3 推荐点选择为 **Max85** 目标导向选点，并新增可选增量元数据字段 `l0_feasible_by_scenario` 与 `scale_hurdles`）  
> **更新日期**：2026-12-29  
> **替代说明**：§5 Q3 推荐点选择规则与可选增量元数据替代 v1.6；其余 Layer 1 / Layer 2 / Layer 3 公式与冻结契约逐位继承 v1.6。  
> **适用范围**：通用跨境电商单店日度费比决策计算引擎（支持多国家、多币种、多生命周期、多类目）  
> **下游衔接**：`ARCHITECTURE.md` → 计算内核代码实现 → 双语交互式决策前端

---

## 1. 规格定位、三层混合范式与数学不变性契约

基于洁净室 EDA 与可识别性审计结论（`EDA_IDENTIFIABILITY_AUDIT.md` v1.1），本规格确立**三层混合建模范式**：

1. **Layer 1：精确会计恒等式内核（Exact Accounting Kernel）**——锁定 Q1–Q4 的会计定义、成对掩码聚合口径、平台 ROI 护栏与达标主不等式，作为全平台单一事实源（SSOT）。
2. **Layer 2：生命周期自适应统计模块（Lifecycle-Adaptive Estimation）**——按有效样本深度路由至 `L0 / L1 / L2`，执行无泄漏汇率自校准、无量纲归一化、非大促近期加权基线估计、加权控消耗大促校准与两分量加权中心化移动块自助法（MBB）。
3. **Layer 3：斜率情景包络模块（Slope Scenario Envelope）**——以非大促近期加权质心为枢轴旋转边际回报斜率，构造低斜率 / 基准 / 高斜率三档情景（支持运营滑块覆写）。

### 核心决策目标（v1.7 显式重申）
- **在满足费比达标概率约束（$\hat{P}_{\text{hit}} \ge \theta$）的前提下最大化 GMV**（即在不跌破置信目标的前提下尽可能充分释放有效投放消耗，而不是默认收缩到可行区间中点）。

### 核心数学不变性契约
- **脱敏等比例缩放不变性**：全部金额列乘以任意常数 $c > 0$，所有比率输出、相对区间、Q2 三态判定、Q3 推荐点比例位置与 Q4 切换信号严格不变。
- **多币种与量纲无关性**：内部严禁硬编码特定币种或绝对金额阈值；统计估计在无量纲归一化空间执行。
- **单一事实源一致性**：Q1–Q4 共享同一日度结构方程、同一约束集合与同一可行性判据，杜绝跨板块冲突。

---

## 2. 数据预处理、无泄漏汇率校准与 L0/L1/L2 路由

### 2.1 输入契约与配置参数
读取规范日度表（`DATA_CONTRACT.md` v1.4）与店铺配置 $\mathcal{P} = (\rho^*, G^*, B_{\text{quota}}, S_{\text{cap}}, \overline{\text{ROI}}_{\max}, e_{\text{user}}, \texttt{deduct\_refund\_in\_gmv})$：
- **配置项计价币种**：$G^*, B_{\text{quota}}, S_{\text{cap}}$ 统一采用引擎计价币种 $C$（默认 `ad_currency`；若前端按声明币种录入则经 §2.2 汇率换算）。当 $B_{\text{quota}}$ 按上月本币 GMV 比例 $\alpha_{\text{quota}}$ 自动计算且上月无双侧汇率时，按当月无泄漏汇率 $\hat{e}_{m,\tau}$ 折算至币种 $C$。
- **免审批软余额与搜索上界 $S_{\text{cap}} \ge 0$**：
  - **已配置 $B_{\text{quota}}$**：令 $B_{\text{rem}}^{\text{soft}} \equiv \max(0,\, B_{\text{quota}} - S_{\text{obs}})$；搜索上界 $S_{\text{cap}}$ 默认取 $B_{\text{rem}}^{\text{soft}}$（超额或拟超额扩投/冲 GMV 时由运营录入审批额度 $S_{\text{cap}}$）。
  - **未配置 $B_{\text{quota}}$、已录入 $S_{\text{cap}}$**：无月度软额度限制（$B_{\text{rem}}^{\text{soft}} \equiv S_{\text{cap}}$），搜索上界与 Q4 预算均取 $S_{\text{cap}}$。
  - **未配置 $B_{\text{quota}}$ 且未录入 $S_{\text{cap}}$**：令 $B_{\text{rem}}^{\text{soft}} \equiv S_{\text{rem}}^{\text{sq}}$、搜索上界 $S_{\text{cap}} \equiv S_{\text{rem}}^{\text{sq}}$（正常评估停投、缩投与维持现状，扩投区 $(S_{\text{rem}}^{\text{sq}}, S_{\text{cap}}]=\varnothing$ 自动封锁）；并标记预算未显式确认，要求运营显式录入 $S_{\text{cap}}$ 后再开放扩投或 Q4 冲 GMV。
- **有效本币 GMV**：
  $$G_{\text{eff},t} = \begin{cases} \max(0,\ G_{\text{local},t} - R_{\text{local},t}), & \text{if } \texttt{deduct\_refund\_in\_gmv} = \text{True} \\ G_{\text{local},t}, & \text{if } \texttt{deduct\_refund\_in\_gmv} = \text{False（默认）} \end{cases}$$
- **有效日度总广告支出**：$S_{\text{ad\_tot},t} = S_{\text{ad},t} + S_{\text{other\_ad},t}$（当前 $S_{\text{other\_ad},t} \equiv 0$）。

### 2.2 多币种无泄漏汇率自校准（Strict $t \le \tau$）
将异币种双侧数据单次直转至统一计价币种 $C$（默认 `ad_currency`）：
1. **同币种或 API 统一币种模式**：$\hat{e}_{m,\tau} \equiv 1.0$。
2. **手工上传异币种模式**：对任意自然月 $m$，在决策时点 $\tau$ 仅使用该月内**截至 $\tau$ 日（$t \le \tau$）**的高信度行：
   $$\mathcal{V}_{m,\tau} = \left\{ t \in m \;\middle|\; t \le \tau \;\land\; a_t \ge 0.20 \;\land\; Y_{\text{ad},t} > 0 \;\land\; GR_{\text{local},t} > 0 \right\}$$
   - 若 $|\mathcal{V}_{m,\tau}| \ge 3$，取抗离群中位数：
     $$\hat{e}_{m,\tau} = \operatorname{median}_{t \in \mathcal{V}_{m,\tau}}\!\left(\frac{GR_{\text{local},t} \cdot a_t}{Y_{\text{ad},t}}\right)$$
   - 若 $|\mathcal{V}_{m,\tau}| < 3$，依次回退至上一有效月 $\hat{e}_{m-1}$ 或配置项 `fallback_fx_rate`（$e_{\text{user}}$）。历史纯经营侧月份（无广告列）无需汇率换算，直接以本币 $G_{\text{eff},t}$ 供 §4.1 L2 星期回归使用。
3. **统一币种映射（双侧有效行）**：$G_t = G_{\text{eff},t} / \hat{e}_{m,\tau}$、$GR_t = GR_{\text{local},t} / \hat{e}_{m,\tau}$、$S_t = S_{\text{ad\_tot},t}$、$Y_t = Y_{\text{ad},t}$。

### 2.3 无量纲归一化
取近 90 天双侧成对窗口 $\mathcal{W}_\tau$（见 §2.4）内非零活跃日（$G_t > 0$）的参考尺度 $\bar{G}_{\text{ref}} = \operatorname{median}(G_t)$（若为 0 则取均值）。统计估计在无量纲变量 $\tilde{G}_t = G_t / \bar{G}_{\text{ref}}$、$\tilde{S}_t = S_t / \bar{G}_{\text{ref}}$ 上执行，输出还原至币种 $C$。

### 2.4 生命周期自适应能力路由（MECE 优先级判定）
严格按 `DATA_CONTRACT.md` v1.4 §3.1 因果规则（截至 $\tau$ 日，$t \le \tau$，首次出现连续 3 天 $G_{\text{local},t} > 0$ 之前的日期标为 `is_cold_start = 1`，其余为 `0`）筛选非冷启动样本。取近 90 天内 `is_cold_start = 0` 且具备有效统一币种 $(S_t, G_t)$ 的成对样本集 $\mathcal{W}_\tau$，划分为非大促子集 $\mathcal{W}_\tau^{\text{np}} \equiv \{t \in \mathcal{W}_\tau \mid \text{promo}_t = 0\}$ 与大促子集 $\mathcal{W}_\tau^{\text{p}} \equiv \{t \in \mathcal{W}_\tau \mid \text{promo}_t = 1\}$。统计 $N_{\text{pair}}^{\text{np}} = |\mathcal{W}_\tau^{\text{np}}|$、$N_{\text{act}}^{\text{np}} = |\{t \in \mathcal{W}_\tau^{\text{np}} \mid G_t > 0\}|$，以及**全历史（$t \le \tau$，含纯经营侧历史）** `is_cold_start = 0` 的完整自然月数 $M_{\text{full}}$ 与大促天数 $N_{\text{promo}}$。按 **L0 → L2 → L1** 互斥优先级路由：

| 优先级与等级 | 触发条件（互斥完备） | 启用的数学模块 |
|---|---|---|
| **1. L0：会计推演模式** | $N_{\text{pair}}^{\text{np}} < 7$ 或 $N_{\text{act}}^{\text{np}} < 7$ 或 $S_t$ 在 $\mathcal{W}_\tau^{\text{np}}$ 上无变异（或 §4.2 $\hat{b}_1 \le 0$ 降级） | 仅运行 **Layer 1 会计内核** + 运营手动情景滑块（§5 L0 确定性判定） |
| **2. L2：成熟周期模式** | 不满足 L0，且全历史（$t \le \tau$）满足 $M_{\text{full}} \ge 3$ 且 $N_{\text{promo}} \ge 6$ | **Layer 1 + Layer 2（本币星期因子、非大促 WLS、加权控消耗大促校准与两分量加权 MBB）+ Layer 3** |
| **3. L1：自适应混合模式** | 其余全部情况 | **Layer 1 + Layer 2（非大促 WLS、加权控消耗大促校准与两分量加权 MBB）+ Layer 3** |

---

## 3. Layer 1：统一会计恒等式、主不等式与平台 ROI 护栏

设当月共 $T$ 天，决策点 $\tau \in \{1, \dots, T-1\}$，剩余天数 $H = T - \tau$，剩余周期 $\mathcal{R}_\tau = \{\tau+1, \dots, T\}$。

### 3.1 成对掩码与四大精确恒等式
显式定义**成对观测掩码**以兼容 Tier 2 局部缺失行（如 `12/28`–`12/31`）并防止除零：
$$\mathcal{P}_\tau \equiv \left\{ t \in \{1, \dots, \tau\} \;\middle|\; Y_t \text{ 已观测} \right\}$$

1. **已实现累计确定量（全量考核口径）**：$S_{\text{obs}} \equiv \sum_{t=1}^{\tau} S_t$、$G_{\text{obs}} \equiv \sum_{t=1}^{\tau} G_t$，当前考核费比 $\rho_{1:\tau}^{\text{obs}} \equiv S_{\text{obs}} / G_{\text{obs}}$（$G_{\text{obs}} = 0$ 时返回 `null`）。
2. **平台侧累计 ROI 与累计桥接系数（严格按掩码 $\mathcal{P}_\tau$ 比值之和计算，禁止对日度比值求平均）**：
   $$\text{ROI}_{\mathcal{P}_\tau}^{\text{plat}} \equiv \frac{\sum_{t \in \mathcal{P}_\tau} Y_t}{\sum_{t \in \mathcal{P}_\tau} S_t}\quad \left(\sum_{t \in \mathcal{P}_\tau} S_t > 0\right), \qquad \kappa_{\mathcal{P}_\tau} \equiv \frac{\sum_{t \in \mathcal{P}_\tau} G_t}{\sum_{t \in \mathcal{P}_\tau} Y_t}\quad \left(\sum_{t \in \mathcal{P}_\tau} Y_t > 0\right)$$
   分母为 0 时返回 `null`。当 $\mathcal{P}_\tau = \{1, \dots, \tau\}$ 时精确满足 $\rho_{1:\tau}^{\text{obs}} \equiv 1 / (\text{ROI}_{\mathcal{P}_\tau}^{\text{plat}} \cdot \kappa_{\mathcal{P}_\tau})$；若 $|\mathcal{P}_\tau| < \tau$，面板标注覆盖天数 $|\mathcal{P}_\tau|/\tau$。
3. **公司侧月末考核费比**：
   $$\rho_{1:T}(S_{\text{rem}}, G_{\text{rem}}) \equiv \begin{cases} \dfrac{S_{\text{obs}} + S_{\text{rem}}}{G_{\text{obs}} + G_{\text{rem}}}, & G_{\text{obs}} + G_{\text{rem}} > 0 \\ \texttt{null}, & G_{\text{obs}} + G_{\text{rem}} = 0 \land S_{\text{obs}} + S_{\text{rem}} = 0 \\ +\infty, & G_{\text{obs}} + G_{\text{rem}} = 0 \land S_{\text{obs}} + S_{\text{rem}} > 0 \end{cases}$$
   当 $G_{\text{obs}} + G_{\text{rem}} = 0$ 时费比无定义，一律判为**未达标**。
4. **最低所需剩余全店 GMV**：
   $$G_{\text{req}}(\tau;\, S_{\text{rem}},\, \rho^*) \equiv \max\!\left(0,\ \frac{S_{\text{obs}} + S_{\text{rem}}}{\rho^*} - G_{\text{obs}}\right)$$

### 3.2 统一结构方程与达标主不等式
在任意情景状态 $\omega = (\hat{g}_0,\, m)$（$\hat{g}_0 \ge 0,\ m \ge 0$）与日历因子 $\{\psi_t > 0\}_{t \in \mathcal{R}_\tau}$ 下，单日期望全店 GMV 统一定义为：
$$\hat{G}_t(S_t;\, \omega) = \psi_t \cdot \left(\hat{g}_0 + m\, S_t\right)$$
其中 **L0 模式**的日历因子取平销日 $\psi_t = 1.0$、大促日取配置值 $\psi_{\text{promo}}$（默认 `1.15`，可调）；**L1 / L2 模式**的 $\psi_t$ 由 §4.1–§4.2 给出。

在 Q1–Q3 按日均匀分配消耗 $S_t = S_{\text{rem}} / H$ 约定下，对剩余周期求和得：
$$G_{\text{rem}}(S_{\text{rem}};\, \omega) = G_{\text{org,rem}}(\omega) + \bar{m}(\omega) \cdot S_{\text{rem}}$$
其中：
$$G_{\text{org,rem}}(\omega) \equiv \hat{g}_0 \sum_{t \in \mathcal{R}_\tau} \psi_t, \qquad \bar{m}(\omega) \equiv m \cdot \bar{\psi}_{\text{rem}}, \qquad \bar{\psi}_{\text{rem}} \equiv \frac{1}{H}\sum_{t \in \mathcal{R}_\tau} \psi_t$$
代入 $G_{\text{obs}} + G_{\text{rem}} > 0$ 且 $\rho_{1:T} \le \rho^*$ 得**达标主不等式**：
$$\left(1 - \rho^* \bar{m}\right) S_{\text{rem}} \le \Delta_0(\omega), \qquad \Delta_0(\omega) \equiv \rho^*\!\left(G_{\text{obs}} + G_{\text{org,rem}}(\omega)\right) - S_{\text{obs}}$$

在 $[0, S_{\text{cap}}]$ 上，主不等式对应的**点估计会计可行区间 $\mathcal{I}_{\text{feas}}(\omega)$** 由下表确定（L0 直接用于 Q2/Q3 决策；L1/L2 作为点估计解释分解，实际判定以 §5 概率判据为准）；**零分母规则**：若 $G_{\text{obs}} + G_{\text{org,rem}}(\omega) = 0$，须从下表结果中剔除单点 $S_{\text{rem}} = 0$（故此时若 $m = 0$ 或 $S_{\text{cap}} = 0$ 则 $\mathcal{I}_{\text{feas}}(\omega) = \varnothing$，若 $\bar{m} \ge 1/\rho^*$ 且 $S_{\text{cap}} > 0$ 则为 $(0, S_{\text{cap}}]$）：

| 代数域 | 条件 | 点估计会计可行区间 $\mathcal{I}_{\text{feas}}(\omega) \subseteq [0, S_{\text{cap}}]$ |
|---|---|---|
| **域 A** | $\Delta_0 \ge 0$ 且 $\bar{m} < 1/\rho^*$ | $\left[0,\ \min\!\left(S_{\text{rem}}^{\max},\, S_{\text{cap}}\right)\right]$，其中 $S_{\text{rem}}^{\max} \equiv \dfrac{\Delta_0}{1 - \rho^* \bar{m}}$ |
| **域 B** | $\Delta_0 \ge 0$ 且 $\bar{m} \ge 1/\rho^*$ | $\left[0,\ S_{\text{cap}}\right]$（全区间可行） |
| **域 C1** | $\Delta_0 < 0$ 且 $\bar{m} > 1/\rho^*$ | 令 $S_{\text{rem}}^{\min} \equiv \dfrac{|\Delta_0|}{\rho^* \bar{m} - 1}$；若 $S_{\text{rem}}^{\min} \le S_{\text{cap}}$ 则为 $\left[S_{\text{rem}}^{\min},\ S_{\text{cap}}\right]$，否则为 $\varnothing$ |
| **域 C2** | $\Delta_0 < 0$ 且 $\bar{m} \le 1/\rho^*$ | $\varnothing$（点估计严格不可行） |

### 3.3 平台侧所需 ROI 近似护栏（仅在扩投高消耗段启用）
记现状延续剩余总消耗为 $S_{\text{rem}}^{\text{sq}} \equiv H \cdot \bar{S}_{\text{ref}}$（L1/L2 取 $\bar{S}_{\text{ref}} = \bar{S}_w$；L0 取 $\bar{S}_{\text{ref}} = S_{\text{obs}}/\tau$ 或运营输入的参考日耗）。定义高投放成对参考集：
$$\mathcal{H}_\tau \equiv \left\{ t \in \mathcal{W}_\tau \;\middle|\; Y_t \text{ 已观测} \;\land\; Y_t > 0 \;\land\; S_t \ge \bar{S}_{\text{ref}} \;\land\; S_t > 0 \right\}$$
（若为空则回退至 $\mathcal{W}_\tau$ 或 $\mathcal{P}_\tau$ 内全部正消耗正收入成对日），按比值之和计算高投放段桥接系数与实际平台 ROI：
$$\hat{\kappa}_{\text{rem}} \equiv \frac{\sum_{t \in \mathcal{H}_\tau} G_t}{\sum_{t \in \mathcal{H}_\tau} Y_t}, \qquad \text{ROI}_{\mathcal{H}_\tau}^{\text{plat}} \equiv \frac{\sum_{t \in \mathcal{H}_\tau} Y_t}{\sum_{t \in \mathcal{H}_\tau} S_t}$$
对应平台侧所需全口径 ROI 为：
$$\text{ROI}_{\text{rem}}^{\text{plat,req}}(S_{\text{rem}}) \equiv \frac{G_{\text{req}}(\tau;\, S_{\text{rem}},\, \rho^*)}{S_{\text{rem}} \cdot \hat{\kappa}_{\text{rem}}}$$
因 $Y_t$ 含投放期自然订单，强自然流店实测 $\text{ROI}_{\mathcal{H}_\tau}^{\text{plat}}$ 可能高于设置上限 $\overline{\text{ROI}}_{\max}$，故硬护栏上限取 $\text{ROI}_{\text{guard}} \equiv \max\!\left(\overline{\text{ROI}}_{\max},\, \text{ROI}_{\mathcal{H}_\tau}^{\text{plat}}\right)$。护栏仅在**扩投段**（$S_{\text{rem}} > S_{\text{rem}}^{\text{sq}}$）启用；停投、缩投与维持现状（$S_{\text{rem}} \le S_{\text{rem}}^{\text{sq}}$）不启用护栏（若 $\mathcal{H}_\tau = \varnothing$ 则跳过护栏）。由此定义与情景无关的有界闭硬约束集：
$$\mathcal{C}_{\text{hard}} = \left[0,\, \min\!\left(S_{\text{rem}}^{\text{sq}},\, S_{\text{cap}}\right)\right] \;\cup\; \left\{ S_{\text{rem}} \in \left[S_{\text{rem}}^{\text{sq}},\, S_{\text{cap}}\right] \;\middle|\; S_{\text{rem}} > 0 \;\land\; \text{ROI}_{\text{rem}}^{\text{plat,req}}(S_{\text{rem}}) \le \text{ROI}_{\text{guard}} \right\}$$

---

## 4. Layer 2 & Layer 3：无泄漏估计、质心枢轴情景与两分量加权 MBB 引擎（L1 / L2）

### 4.1 本币星期因子与非大促加权最小二乘（Strict $t \le \tau$）
1. **星期调制因子 $\psi_{\text{dow},t}$**：
   - **L1 模式**：$\psi_{\text{dow},t} \equiv 1.0$。
   - **L2 模式**：仅在**截至 $\tau$ 日（$t \le \tau$）**的全历史 `is_cold_start = 0` 活跃日（$G_{\text{eff},t} > 0$，直接采用本币口径，月固定效应 $\alpha_m$ 精确吸收汇率差异 $-\ln\hat{e}_m$，无缝兼容纯经营侧历史月）上拟合：
     $$\ln G_{\text{eff},t} = \alpha_m + \sum_{d=1}^{6}\beta_d \mathbb{I}(\text{dow}_t = d) + \gamma_p \mathbb{I}(\text{promo}_t = 1) + u_t \quad (\beta_0 \equiv 0)$$
     仅提取均值归一化的星期因子（$\gamma_p$ 仅作控制项，**不**用于大促因子估计）：
     $$\hat{\psi}_{\text{dow}}(d) = \exp\!\left(\hat{\beta}_d - \frac{1}{7}\sum_{j=0}^{6}\hat{\beta}_j\right), \qquad \psi_{\text{dow},t} = \hat{\psi}_{\text{dow}}(\text{dow}_t)$$
2. **非大促 WLS 与加权质心**：在非大促成对集 $\mathcal{W}_\tau^{\text{np}}$ 上，赋时间衰减权 $w_t = 2^{-(\tau - t)/h}$（默认半衰期 $h = 14$ 天），对去星期化序列 $G_t^{\text{dow}} \equiv G_t / \psi_{\text{dow},t}$ 拟合 WLS：$G_t^{\text{dow}} = \hat{b}_0 + \hat{b}_1 S_t + e_t$，并记录加权质心：
   $$\bar{S}_w = \frac{\sum_{t \in \mathcal{W}_\tau^{\text{np}}} w_t S_t}{\sum_{t \in \mathcal{W}_\tau^{\text{np}}} w_t} > 0, \qquad \bar{G}_w = \frac{\sum_{t \in \mathcal{W}_\tau^{\text{np}}} w_t G_t^{\text{dow}}}{\sum_{t \in \mathcal{W}_\tau^{\text{np}}} w_t} > 0$$

### 4.2 斜率情景包络与加权控消耗大促因子
1. **斜率可识别性与约束观测拟合线**：令边际斜率物理上限 $m_{\max} = \min\!\left(\overline{\text{ROI}}_{\max} \cdot \hat{s}_{\text{recent}},\; \bar{G}_w / \bar{S}_w\right) > 0$（$\hat{s}_{\text{recent}} = \sum G_t / \sum GR_t$ 取近期有效 $GR_t > 0$ 成对日比值之和，缺失时回退 $1.0$）：
   - **若 $\hat{b}_1 \le 0$（斜率不可识别）**：历史数据无法识别正向边际投放回报，自动降级至 **L0 手动滑块推演**；初始默认情景严格取单点 $\Omega_{\text{L0}} = \{(\bar{G}_w,\, 0)\}$（$[0,\, m_{\max}]$ 仅作前端滑块边界，在运营手动设定 $m > 0$ 前，§5 Q3 扩投门禁与 Q4 门禁自动封锁扩投推荐与冲 GMV 分配）。
   - **若 $\hat{b}_1 > 0$**：定义截断观测斜率与截距：
     $$\hat{b}_1^{+} = \min\!\left(\hat{b}_1,\; m_{\max}\right) > 0, \qquad \hat{g}_0^{\text{fit}} = \bar{G}_w - \hat{b}_1^{+} \bar{S}_w \ge 0$$
2. **三档斜率情景 $\mathcal{S} = \{\text{lo},\, \text{mid},\, \text{hi}\}$（支持运营滑块覆写）**：取 $(\eta_{\text{lo}},\, \eta_{\text{mid}},\, \eta_{\text{hi}}) = (0.60,\, 0.80,\, 1.00)$，
   $$m_k = \eta_k\,\hat{b}_1^{+} > 0, \qquad \hat{g}_{0,k} = \bar{G}_w - m_k\,\bar{S}_w \ge 0 \qquad (k \in \mathcal{S})$$
3. **同期局部控消耗大促因子 $\hat{\psi}_{\text{promo}}$ 与总日历因子 $\psi_t$**：
   - 当 $|\mathcal{W}_\tau^{\text{p}}| \ge 3$ 时，为消除跨月增长/衰退引起的跨期反事实偏差，对每个历史大促日 $t_p \in \mathcal{W}_\tau^{\text{p}}$ 复用同一半衰期 $h = 14$ 天（**不引入新常数**），在严格因果非大促窗 $\mathcal{W}_\tau^{\text{np}}$（$t \le \tau$）上以对称局部核 $k(t; t_p) = 2^{-|t - t_p|/h}$ 估计大促当时的局部无大促反事实基线 $(\hat{g}_0(t_p), \hat{b}_1^{+}(t_p))$：
     $$\hat{b}_1^{+}(t_p) = \text{clip}\!\left(\hat{b}_1^{\text{loc}}(t_p),\; 0,\; m_{\max}\right), \qquad \hat{g}_0(t_p) = \max\!\left(0,\; \bar{G}^{\text{loc}}(t_p) - \hat{b}_1^{+}(t_p)\bar{S}^{\text{loc}}(t_p)\right)$$
     （当局部消耗加权方差 $\le 10^{-12}$ 时退化为 $\hat{b}_1^{\text{loc}}(t_p) = 0$）。再按近远衰减权 $w_{t_p} = 2^{-(\tau - t_p)/h}$ 汇总并施加乘法中性元非劣下界 `1.0`（仅作用于自动估计，不限制运营手动滑块覆写）：
     $$\hat{\psi}_{\text{promo}}^{\text{loc}} = \frac{\sum_{t_p \in \mathcal{W}_\tau^{\text{p}}} w_{t_p}\, G_{t_p}}{\sum_{t_p \in \mathcal{W}_\tau^{\text{p}}} w_{t_p}\, \psi_{\text{dow},t_p} \cdot \left(\hat{g}_0(t_p) + \hat{b}_1^{+}(t_p) S_{t_p}\right)}, \qquad \hat{\psi}_{\text{promo}} = \max\!\left(1.0,\; \hat{\psi}_{\text{promo}}^{\text{loc}}\right)$$
     该估计在平稳无噪线性 DGP 下以机器精度精确还原真实大促倍率（含 `1.0` 无增益边界），且全程无量纲、严格因果无泄漏、满足比例缩放不变性。
   - 否则采用可配置默认值 $\psi_{\text{promo}}$（默认 `1.15`，支持运营滑块覆写）。
   - 总日历因子统一为 $\psi_t = \psi_{\text{dow},t} \cdot \hat{\psi}_{\text{promo}}^{\mathbb{I}(\text{promo}_t = 1)}$。代入 §3.2 单日预测式 $\hat{G}_t(S_t;\, k) = \psi_t \cdot (\hat{g}_{0,k} + m_k S_t)$，在现状消耗 $S_t = \bar{S}_w$ 处，**平销日与大促日均严格锚定于 $\bar{G}_w \cdot \psi_t$**；偏离现状时，$S_t < \bar{S}_w$ 下低斜率（`lo`）更有利，$S_t > \bar{S}_w$ 下高斜率（`hi`）更有利。

### 4.3 两分量加权中心化移动块自助法引擎（Two-Component Weighted Centered MBB）
为同时刻画未来剩余周期的日度随机残差波动与有限样本下历史水平估计误差（并杜绝稀疏样本自由度修正除零/爆炸），本引擎保留 `mbb_weighting = "DECAY_BLOCK_WEIGHTED_CENTERED"`、块长 $L = \min(|\mathcal{W}_\tau|,\, \max(2,\, \lfloor |\mathcal{W}_\tau|^{1/3} \rfloor))$、衰减半衰期 $h=14$ 天、$B = 2,000$ 与固定随机种子 `seed = 42`：

1. **无量纲相对残差与加权中心化**：在连续成对窗口 $\mathcal{W}_\tau$ 上，相对实际截断观测拟合模型 $\hat{G}_t^{\text{fit}} \equiv \psi_t \cdot (\hat{g}_0^{\text{fit}} + \hat{b}_1^{+} S_t) \ge 0$ 计算无量纲相对残差：
   $$r_t = \frac{G_t - \hat{G}_t^{\text{fit}}}{\max\!\left(\hat{G}_t^{\text{fit}},\; 0.1\,\bar{G}_{\text{ref}}\right)} \qquad (t \in \mathcal{W}_\tau)$$
   沿用衰减权 $w_t = 2^{-(\tau - t)/h}$（$h = 14$ 天），对全部 $K = |\mathcal{W}_\tau| - L + 1$ 个连续重叠块 $B_j$ 赋予块均值衰减概率，并执行分布中心化：
   $$\bar{w}_j = \frac{1}{L}\sum_{t \in B_j} w_t, \qquad p_j = \frac{\bar{w}_j}{\sum_{i=1}^{K} \bar{w}_i}, \qquad \bar{r}_{\text{MBB}} = \sum_{j=1}^{K} p_j \left(\frac{1}{L}\sum_{t \in B_j} r_t\right), \qquad \tilde{r}_t = r_t - \bar{r}_{\text{MBB}}$$

2. **有效样本量与稀疏样本自由度护栏（Safeguard ①）**：沿用同一衰减权 $w_t = 2^{-(\tau - t)/h}$，计算全窗口与非大促子集的 Kish 有效样本量：
   $$N_{\text{eff}} = \frac{\left(\sum_{t \in \mathcal{W}_\tau} w_t\right)^2}{\sum_{t \in \mathcal{W}_\tau} w_t^2} \ge 1.0, \qquad N_{\text{eff}}^{\text{np}} = \frac{\left(\sum_{t \in \mathcal{W}_\tau^{\text{np}}} w_t\right)^2}{\sum_{t \in \mathcal{W}_\tau^{\text{np}}} w_t^2} \ge 1.0$$
   拟合自由参数个数为：若 `promo_multiplier_source == "SPEND_CONTROLLED_WLS"` 取 $p = 3$，否则取 $p = 2$。定义平滑防除零/防爆炸自由度修正系数并缩放中心化残差：
   $$c_{\text{dof}} = \sqrt{\frac{N_{\text{eff}}}{\max\!\left(0.5\,N_{\text{eff}},\; N_{\text{eff}} - p\right)}} \in \left[1.0,\; \sqrt{2}\right], \qquad \tilde{r}_t^{\text{adj}} = c_{\text{dof}} \cdot \left(r_t - \bar{r}_{\text{MBB}}\right)$$
   - 对健康样本窗（$N_{\text{eff}} \ge 2p$），$c_{\text{dof}}$ 严格等于教科书值 $\sqrt{N_{\text{eff}} / (N_{\text{eff}} - p)}$；
   - 对稀疏样本窗（$N_{\text{eff}} < 2p$，含 $N_{\text{eff}} \le p$），$c_{\text{dof}}$ 平滑饱和于 $\sqrt{2} \approx 1.4142$，零除零、零爆炸；
   - 因 $c_{\text{dof}}$ 为正标量常数，严格保持 $|\mathbb{E}_{\text{MBB}}[\tilde{r}^{\text{adj}}]| = c_{\text{dof}} \cdot |\mathbb{E}_{\text{MBB}}[\tilde{r}]| < 10^{-12}$。

3. **精确取整、独立块重抽样复用与乘性合成（Safeguard ②）**：采用与编程语言无关的半向上取整（half-up rounding）确定历史水平误差抽样长度：
   $$M_{\text{hist}} = \max\!\left(1,\; \lfloor N_{\text{eff}}^{\text{np}} + 0.5 \rfloor\right) \in \mathbb{Z}_{\ge 1}$$
   在**同一**重叠块池（由 $\tilde{r}_t^{\text{adj}}$ 构成的 $K$ 个长度为 $L$ 的连续块）与块均值衰减概率 $\{p_j\}_{j=1}^K$ 上，使用单一确定性随机数生成器 `rng = np.random.default_rng(42)` 依次有放回抽取：
   1. $B = 2,000$ 条未来残差路径 `r_fut`，形状为 $(B, H)$；
   2. $B = 2,000$ 条**相互独立**的历史水平误差路径 `r_hist`，形状为 $(B, M_{\text{hist}})$。
   计算每条自助样本的历史水平误差均值与非负水平乘子：
   $$\bar{\delta}_{\text{level}}^{(b)} = \frac{1}{M_{\text{hist}}}\sum_{u=1}^{M_{\text{hist}}} r_{\text{hist},u}^{(b)}, \qquad \lambda_{\text{level}}^{(b)} = \max\!\left(0,\; 1 + \bar{\delta}_{\text{level}}^{(b)}\right) \ge 0$$

4. **剩余 GMV 模拟与达标概率**：对任意日度消耗计划 $\{S_t\}_{t \in \mathcal{R}_\tau}$（Q1–Q3 取 $S_t = S_{\text{rem}}/H$；Q4 取 $S_t = S_t^{\text{push}}$）与情景 $k \in \mathcal{S}$，以乘性形式合成剩余 GMV：
   $$G_{\text{rem}}^{(b)}(\{S_t\};\, k) = \max\!\left(0,\; 1 + \bar{\delta}_{\text{level}}^{(b)}\right) \cdot \sum_{t \in \mathcal{R}_\tau} \max\!\left(0,\; \hat{G}_t(S_t;\, k)\cdot\left(1 + r_{\text{fut},t}^{(b)}\right)\right)$$
   - **Q1–Q3 均匀消耗**：记 $M^{(b)} \equiv \lambda_{\text{level}}^{(b)} \cdot \sum_{t \in \mathcal{R}_\tau} \psi_t \max\!\left(0,\, 1 + r_{\text{fut},t}^{(b)}\right) \ge 0$，则 $G_{\text{rem}}^{(b)} = (\hat{g}_{0,k} + m_k S_{\text{rem}}/H)\cdot M^{(b)}$；
   - **Q4 非均匀消耗**：逐日乘性残差求和后乘以同一非负水平乘子 $\lambda_{\text{level}}^{(b)}$。
   按 §3.1 零分母规则计算 $\rho_{1:T}^{(b)}$（仅在 $G_{\text{obs}} + G_{\text{rem}}^{(b)} > 0$ 且 $\rho^*(G_{\text{obs}} + G_{\text{rem}}^{(b)}) \ge S_{\text{obs}} + \sum_{t \in \mathcal{R}_\tau} S_t$ 时计为达标，严禁除零），输出有效样本经验分位数 $[P_{10}, P_{50}, P_{90}]$ 及达标概率：
   $$\hat{P}_{\text{hit}}(S_{\text{rem}};\, k) = \frac{1}{B}\sum_{b=1}^{B}\mathbb{I}\!\left(G_{\text{obs}} + G_{\text{rem}}^{(b)} > 0 \;\land\; \rho^*\!\left(G_{\text{obs}} + G_{\text{rem}}^{(b)}\right) \ge S_{\text{obs}} + S_{\text{rem}}\right)$$

---

## 5. Q1–Q4 统一求解逻辑与规范输出

定义免审批可行域 $\mathcal{C}_{\text{soft}} \equiv \mathcal{C}_{\text{hard}} \cap [0,\, \min(S_{\text{cap}},\, B_{\text{rem}}^{\text{soft}})]$ 与全审批可行域 $\mathcal{C}_{\text{all}} \equiv \mathcal{C}_{\text{hard}} \cap [0,\, S_{\text{cap}}]$（因 $0 \in \mathcal{C}_{\text{soft}} \subseteq \mathcal{C}_{\text{all}}$，二者均为非空有界闭集）。

### Q1：看清现状（口径对齐与现状延续）
- **已实现对齐面板（全等级通用）**：输出 $\rho_{1:\tau}^{\text{obs}}$、成对掩码 $\mathcal{P}_\tau$ 上的 $\text{ROI}_{\mathcal{P}_\tau}^{\text{plat}}$ 与 $\kappa_{\mathcal{P}_\tau}$（若 $|\mathcal{P}_\tau| < \tau$ 标注覆盖天数），以及近期 $\hat{s}$ 与 $\hat{a}$。
- **现状延续推演（$S_{\text{rem}}^{\text{sq}} = H \cdot \bar{S}_{\text{ref}}$）**：
  - **L1 / L2**：经 MBB 输出月末费比 $[P_{10}^{\text{sq}}, P_{50}^{\text{sq}}, P_{90}^{\text{sq}}]$ 与 $\hat{P}_{\text{hit}}^{\text{sq}}$（三档情景结果完全一致）。
  - **L0**：输出滑块情景集 $\Omega_{\text{L0}}$ 下的确定性月末费比区间（标注“无概率区间”）。

### Q2：判断能不能救（有界搜索 + 严格优先级互斥三态）
- **L1 / L2 概率判定**：记基准情景为 `mid`，
  $$P_{\text{soft}}^{\text{base}} = \max_{S \in \mathcal{C}_{\text{soft}}} \hat{P}_{\text{hit}}(S;\, \text{mid}), \qquad P_{\text{all}}(k) = \max_{S \in \mathcal{C}_{\text{all}}} \hat{P}_{\text{hit}}(S;\, k), \qquad P_{\text{all}}^{\max} = \max_{k \in \mathcal{S}} P_{\text{all}}(k)$$
  按 **可行 → 边界敏感 → 客观不可行** 严格优先级判定（100% 互斥完备）：
  1. **可行（Feasible）**：$P_{\text{soft}}^{\text{base}} \ge 0.70$；
  2. **边界敏感（Borderline）**：不满足“可行”，且 $P_{\text{all}}^{\max} \ge 0.30$；
  3. **客观不可行（Infeasible）**：其余全部情况（即三档斜率情景在 $\mathcal{C}_{\text{all}}$ 上的最大 $\hat{P}_{\text{hit}}$ 均 $< 0.30$）。
- **L0 确定性判定**：由运营输入滑块情景集 $\Omega_{\text{L0}} = \{\omega_{\text{lo}}, \omega_{\text{mid}}, \omega_{\text{hi}}\}$（单点情景时三者相同），按 §3.2 会计可行区间 $\mathcal{I}_{\text{feas}}(\omega)$ 判定（UI 标注“无概率区间”）：
  1. **可行（Feasible）**：存在跨全部情景的**共同**免审批可行投放额，即 $\left(\bigcap_{\omega \in \Omega_{\text{L0}}} \mathcal{I}_{\text{feas}}(\omega)\right) \cap \mathcal{C}_{\text{soft}} \neq \varnothing$；
  2. **边界敏感（Borderline）**：不满足“可行”，且 $\exists \omega \in \Omega_{\text{L0}}$ 使 $\mathcal{I}_{\text{feas}}(\omega) \cap \mathcal{C}_{\text{all}} \neq \varnothing$；
  3. **客观不可行（Infeasible）**：$\forall \omega \in \Omega_{\text{L0}},\ \mathcal{I}_{\text{feas}}(\omega) \cap \mathcal{C}_{\text{all}} = \varnothing$。
  - **可选增量元数据（v1.7）**：L0 模式下额外输出 `Q2Feasibility.l0_feasible_by_scenario: Optional[dict[ScenarioKey, bool]]`，逐档记录 $\mathcal{I}_{\text{feas}}(\omega_k) \cap \mathcal{C}_{\text{all}} \neq \varnothing$ 的布尔结果；L1/L2 模式下保持为 `None`。

### Q3：能救，怎么投（与 Q2 同判据生成动作卡 + **v1.7 Max85 选点**）
当 Q2 为**可行**或**边界敏感**时，按与 Q2 完全一致的判据构造**非空有效可行集 $\mathcal{I}_{\text{eff}}$**：
- **L1 / L2**：$\mathcal{I}_{\text{eff}} \equiv \left\{ S \in \mathcal{C}_{\text{all}} \;\middle|\; \hat{P}_{\text{hit}}(S;\, k^*) \ge \theta \right\}$。Q2 为“可行”时取 $\theta = 0.70,\ k^* = \text{mid}$；Q2 为“边界敏感”时取 $\theta = 0.30$，若 $P_{\text{all}}(\text{mid}) \ge 0.30$ 则取 $k^* = \text{mid}$，否则取 $k^* = \arg\max_{k \in \mathcal{S}} P_{\text{all}}(k)$ 并标注对应斜率情景。
- **L0**：Q2 为“可行”时取跨情景共同可行集 $\mathcal{I}_{\text{eff}} \equiv \left(\bigcap_{\omega \in \Omega_{\text{L0}}} \mathcal{I}_{\text{feas}}(\omega)\right) \cap \mathcal{C}_{\text{all}}$；Q2 为“边界敏感”时取 $\mathcal{I}_{\text{eff}} \equiv \mathcal{I}_{\text{feas}}(\omega^*) \cap \mathcal{C}_{\text{all}}$（若 $\omega_{\text{mid}}$ 非空取 $\omega_{\text{mid}}$，否则取可行情景并标注）。

将 $\mathcal{I}_{\text{eff}}$ 按 $S_{\text{rem}}^{\text{sq}}$ 划分为完备动作集合（数学保证至少一项非空，且缩投、扩投均为单连通区间）：
1. **停投（Stop）**：$\mathcal{I}_{\text{stop}} = \mathcal{I}_{\text{eff}} \cap \{0\}$。非空则可行，输出月末费比（L1/L2 含 $[P_{10}, P_{50}, P_{90}]$ 与 $\hat{P}_{\text{hit}}$；L0 为确定性值）；若 $H > 5$ 天附冷启动摩擦提示。
2. **维持现状（Status Quo）**：先判定 `status_quo_feasible` $\equiv \left(S_{\text{rem}}^{\text{sq}} > 0\ \land\ S_{\text{rem}}^{\text{sq}} \in \mathcal{I}_{\text{eff}}\right)$；若为真，标注“维持当前投放节奏 $S_{\text{rem}}^{\text{sq}}$ 即可达标”。
3. **缩投（Throttle）**：$\mathcal{I}_{\text{throttle}} = \mathcal{I}_{\text{eff}} \cap (0,\, S_{\text{rem}}^{\text{sq}})$。非空则可行，取最宽子区间 $(l,\, u)$：
   - 当 `status_quo_feasible == True` 时，保留明确的控消耗语义，推荐值取区间中点 $S_{\text{rec}}^{\text{th}} = \frac{1}{2}(l + u)$（避免退化贴近 $S_{\text{rem}}^{\text{sq}}$）；
   - 当 `status_quo_feasible == False` 时，按下方 **Max85 选点规则**选取在满足达标概率下最大化 GMV 的推荐消耗（严格 $< S_{\text{rem}}^{\text{sq}}$）。
   - 标注“低消耗段无平台 ROI 约束”。
4. **扩投（Scale）**：当构成 $\mathcal{I}_{\text{eff}}$ 的全部情景均满足 $m = 0$ 时（无正向边际产出，含 $\hat{b}_1 \le 0$ 降级默认态），直接置 $\mathcal{I}_{\text{scale}} = \varnothing$；否则取 $\mathcal{I}_{\text{scale}} = \mathcal{I}_{\text{eff}} \cap (S_{\text{rem}}^{\text{sq}},\, S_{\text{cap}}]$。非空则可行，始终按下方 **Max85 选点规则**选取推荐消耗 $S_{\text{rec}}^{\text{sc}}$，输出对应 $\text{ROI}_{\text{rem}}^{\text{plat,req}}(S_{\text{rec}}^{\text{sc}})$，并执行软约束校验：
   - 若 $S_{\text{rec}}^{\text{sc}} > B_{\text{rem}}^{\text{soft}}$，标注“超常规月度额度，须主管审批”；
   - 若 $\mathcal{H}_\tau \neq \varnothing$ 且 $\text{ROI}_{\text{rem}}^{\text{plat,req}}(S_{\text{rec}}^{\text{sc}}) > 1.20 \cdot \text{ROI}_{\mathcal{H}_\tau}^{\text{plat}}$，标注“短期大幅调高 ROI 存在算法抖动风险”。

#### v1.7 推荐点选择规则（`Max85` — 严格缩放不变）
在目标动作可行区间集合的最宽区间 $[l, u]$（若 $u = l$ 则直接返回 $l$）上：
- **L1 / L2 概率模式**：
  - 若 `use_midpoint == True`（仅 `THROTTLE` 且 `status_quo_feasible == True`），返回中点 $\frac{1}{2}(l + u)$；
  - 否则执行 **Max85**：令严格缩放不变的安全上端 $u_{\text{safe}} = u \cdot (1 - 10^{-9})$（若 $u_{\text{safe}} \le l$ 则取中点 $\frac{1}{2}(l + u)$），开下端安全内点 $l_{\text{eval}} = l$（若闭）或 $l + 10^{-9}(u - l)$（若开；如数值重叠则取 $\frac{1}{2}(l + u_{\text{safe}})$）。令目标概率 $\theta^* = \max(\theta,\, 0.85)$：
    1. 若 $\hat{P}_{\text{hit}}(u_{\text{safe}}) \ge \theta^*$，直接取 $u_{\text{safe}}$；
    2. 否则若 $\hat{P}_{\text{hit}}(l_{\text{eval}}) \ge \theta^*$，在 $[l_{\text{eval}},\, u_{\text{safe}}]$ 上执行 **40 步二分搜索**，取满足 $\hat{P}_{\text{hit}}(S) \ge \theta^*$ 的最大 $S$；
    3. 否则（整个可行区间均 $< 0.85$，如 `[0.70, 0.85)` 或 `BORDERLINE` 的 `[0.30, 0.70)`），取 $u_{\text{safe}}$；若因 1-ULP 阶梯边界导致 $\hat{P}_{\text{hit}}(u_{\text{safe}}) < \theta$，按比例 $u - \alpha(u - l)$ 缩放不变地向 $l_{\text{eval}}$ 平滑回退，确保严格满足 $\hat{P}_{\text{hit}} \ge \theta$。
- **L0 确定性模式**：
  - 若 `use_midpoint == True`（仅 `THROTTLE` 且 `status_quo_feasible == True`），返回中点 $\frac{1}{2}(l + u)$；
  - 否则若右端点闭合，取 $u$；若右端点开放且 $u > l$，取严格缩放不变的 $u \cdot (1 - 10^{-9})$（若 $\le l$ 则取中点）。

#### v1.7 扩投门槛参考（`ActionCard.scale_hurdles` — 可选增量字段）
当 `SCALE` 动作不可行且满足（`verdict == "INFEASIBLE"` 或未仅因 State 3 未确认预算锁死或 `not status_quo_feasible`）时，若 $S_{\text{rem}}^{\text{sq}} > 0$、$H > 0$ 且 $\hat{\kappa}_{\text{rem}} > 0$，计算扩投节奏倍率 $r \in \{1.2,\ 1.5\}$ 下的平台所需 ROI 门槛：
$$S_r = r \cdot S_{\text{rem}}^{\text{sq}}, \qquad \bar{S}_r = \frac{S_r}{H}, \qquad \text{ROI}_{\text{req}}(r) = \frac{G_{\text{req}}(\tau;\, S_r,\, \rho^*)}{S_r \cdot \hat{\kappa}_{\text{rem}}}, \qquad \texttt{exceeds\_roi\_cap} = \left(\text{ROI}_{\text{req}}(r) > \text{ROI}_{\text{guard}}\right)$$
当 `status_quo_feasible == True` 且 `SCALE` 仅因 State 3 未确认预算被锁定时，`scale_hurdles` 保持为 `None`（并保留 `friction_flags=["SCALE_LOCKED_UNCONFIRMED_BUDGET"]` 与 `feasible=False`）。

#### v1.7 可选增量元数据汇总（向后兼容）
- `Q2Feasibility.l0_feasible_by_scenario: Optional[dict[ScenarioKey, bool]] = None`
- `ActionCard.scale_hurdles: Optional[list[ScaleHurdle]] = None`
- `AuditTrace.spec_version: str = "1.7"`

### Q4：救不了，怎么转（审批预算约束下的冲 GMV 启发式分配）
- **触发时机**：Q2 判定为**客观不可行**（或处于**边界敏感**且运营主动选择放弃硬保费比）时触发。
- **前置门禁**：
  1. **预算确认**：若 $B_{\text{quota}}$ 与 $S_{\text{cap}}$ 均未显式配置/录入，或可用预算 $S_{\text{cap}} = 0$，提示运营录入审批额度 $S_{\text{cap}}$ 后再生成冲 GMV 方案；
  2. **边际收益校验**：若处于 L0 且基准情景 $\omega_{\text{mid}}$（或全部情景）满足 $m = 0$（含 $\hat{b}_1 \le 0$ 降级且运营未手动设定正斜率的情形），输出“模型无法支持冲 GMV 收益判断”，**不再给出投放分配方案**。
- **日度分配启发式（非 LP 最优解）**：解除 $\rho_{1:T} \le \rho^*$ 约束，以确认后的审批预算 $S_{\text{cap}} > 0$ 按日历权重 $\psi_t$ 分配至剩余各日：
  $$S_t^{\text{push}} = S_{\text{cap}} \cdot \frac{\psi_t}{\sum_{k \in \mathcal{R}_\tau} \psi_k}$$
  代入 §3.2 统一预测式，统一输出**三档情景（L1/L2 经 §4.3 两分量 MBB 输出区间，L0 输出 $\Omega_{\text{L0}}$ 确定性区间）的预计月末 GMV（含参考目标 $G^*$ 进度）与预计月末费比包络，并以基准情景（`mid` / $\omega_{\text{mid}}$）作为主值**。

---

## 6. 无泄漏条件滚动回测与验收协议

1. **条件响应滚动回测（Conditional Rolling Origin Backtest）**：在完整历史自然月内，按 $\tau \in \{7, 10, 14, 18, 21, 25\}$ 严格截断历史拟合于 $t \le \tau$（涵盖冷启动掩码、汇率校准、本币 L2 星期回归、非大促 WLS、加权控消耗大促因子与两分量加权 MBB 残差池），在**给定同一实际剩余消耗路径 $\{S_t^{\text{actual}}\}_{t=\tau+1}^T$** 的同条件下，评估各模型对月末费比 $\rho_{1:T}$ 的条件响应预测精度：
   - **Baseline 0（朴素平台倒数响应）**：$\hat{G}_{\text{rem}}^{\text{B0}} = \text{ROI}_{\mathcal{P}_\tau}^{\text{plat}} \cdot S_{\text{rem}}^{\text{actual}}$；
   - **Baseline 1（静态常数 $\kappa$ 响应）**：$\hat{G}_{\text{rem}}^{\text{B1}} = \text{ROI}_{\mathcal{P}_\tau}^{\text{plat}} \cdot \kappa_{\mathcal{P}_\tau} \cdot S_{\text{rem}}^{\text{actual}}$；
   - **Proposed（v1.7 三层混合引擎，基准情景 `mid`）**：$\hat{G}_{\text{rem}}^{\text{Prop}} = \sum_{t=\tau+1}^{T} \psi_t \cdot (\hat{g}_{0,\text{mid}} + m_{\text{mid}} S_t^{\text{actual}})$。
   - **L0 原点处置**：凡在截断点 $\tau$ 触发 L0（$N_{\text{pair}}^{\text{np}} < 7$ 或 $\hat{b}_1 \le 0$）的原点无自动点预测，不计入自动 MAE / RMSE 汇总，单独标注为“L0 人工推演触发点”；`B0 / B1 / Proposed` 严格在同一批非 L0 原点上统一代入 $\hat{\rho}_{1:T} = (S_{\text{obs}} + S_{\text{rem}}^{\text{actual}}) / (G_{\text{obs}} + \hat{G}_{\text{rem}})$ 对比 MAE / RMSE（pp）。
2. **工程不变性单元测试**：验证等比例缩放不变性（含 `Max85` 推荐值与 `scale_hurdles` 的 `req_plat_roi`）、多币种等价性、因果冷启动掩码无泄漏、纯经营侧历史月兼容（L2 零 `NaN`）、无大促效应合成数据下 $\hat{b}_1$ 与 $\hat{\psi}_{\text{promo}}=1.0$ 精确还原、大促日质心严格锚定、加权 MBB 残差均值严格为 0、$\hat{b}_1 \le 0$ 降级单点 $\Omega_{\text{L0}}=\{(\bar{G}_w,0)\}$ 且 $m=0$ 拦截扩投/Q4、零总 GMV（$G_{\text{obs}}+G_{\text{rem}}=0$）无除零且 Layer 1/2 判定一致、L0 跨情景交集与 `l0_feasible_by_scenario`、强自然流店扩投护栏不误杀、Q2–Q3 非空一致性、`Max85` 选点与 18 场景分支矩阵以及零未来泄漏断言。

*(注：当前单店样本仅 12 月为完整成对自然月，6 个滚动回测点高度相关，故实测覆盖率与假乐观率在开源 README 中作为**案例验证**而非大样本校准结论呈现。)*

---

## 7. 版本变更记录

| 版本 | 日期 | 变更说明 | 上游依赖版本 |
|---|---|---|---|
| v1.0 | 2026-12-25 | 初版技术建模规格 | `DATA_CONTRACT.md` v1.1、`EDA_IDENTIFIABILITY_AUDIT.md` v1.1 |
| v1.1 | 2026-12-25 | 修复 A1–A8（护栏防停投误杀、$S_{\text{cap}}$ 有界搜索、域表去标签、质心枢轴、MECE 路由、Q4 启发式、成对掩码 $\mathcal{P}_\tau$、防泄漏截断） | `BUSINESS_BRIEF.md` v0.4、`PROBLEM_CHARTER_v0.1.md` v0.1、`DATA_CONTRACT.md` v1.1、`EDA_IDENTIFIABILITY_AUDIT.md` v1.1 |
| v1.2 | 2026-12-25 | 修复 N1–N5 及整体一致性（斜率情景命名与上限截断、日历预测式统一、Q2–Q3 同概率判据、L0 确定性推演、护栏回改全口径且仅扩投段启用），并同步 `DATA_CONTRACT.md` v1.2 | `BUSINESS_BRIEF.md` v0.4、`PROBLEM_CHARTER_v0.1.md` v0.1、`DATA_CONTRACT.md` v1.2、`EDA_IDENTIFIABILITY_AUDIT.md` v1.1 |
| v1.3 | 2026-12-25 | 修复 M1–M2 及澄清项（非大促 WLS + 控消耗大促因子、截断残差池、补齐 L0 日历因子与 Q4 包络主值） | `BUSINESS_BRIEF.md` v0.4、`PROBLEM_CHARTER_v0.1.md` v0.1、`DATA_CONTRACT.md` v1.2、`EDA_IDENTIFIABILITY_AUDIT.md` v1.1 |
| v1.4 | 2026-12-25 | 修复 D1–D8（默认搜索上界 $S_{\text{rem}}^{\text{sq}}$、本币 L2 星期回归与 `fallback_fx_rate`、配置项币种统一、加权控消耗大促与加权中心化 MBB、$\hat{b}_1 \le 0$ 降级 L0、L0 交集判定、护栏兼容强自然流店、同条件滚动回测） | `BUSINESS_BRIEF.md` v0.4、`PROBLEM_CHARTER_v0.1.md` v0.1、`DATA_CONTRACT.md` v1.3、`EDA_IDENTIFIABILITY_AUDIT.md` v1.1 |
| v1.5 | 2026-12-25 | 完成 R1–R4 终审闭环：R1 明确 $\hat{b}_1 \le 0$ 降级初始单点情景 $\Omega_{\text{L0}}=\{(\bar{G}_w,0)\}$ 并在 Q3 扩投增加 $m=0$ 拦截门禁；R2 同步 `DATA_CONTRACT.md` v1.4 `is_cold_start` 字段与严格因果“首次连续 3 日正 GMV 之前”规则；R3 统一 §3.1/§3.2/§4.3 零总 GMV（$G_{\text{obs}}+G_{\text{rem}}=0$）未达标与防除零规则；R4 明确 §6 回测中触发 L0 原点的单独标注与同评估集规则 | `BUSINESS_BRIEF.md` v0.4、`PROBLEM_CHARTER_v0.1.md` v0.1、`DATA_CONTRACT.md` v1.4、`EDA_IDENTIFIABILITY_AUDIT.md` v1.1 |
| v1.6（冻结版） | 2026-12-27 | 升级 §4.3 为两分量加权中心化 MBB 并锁定 Safeguard ①/②：新增 Kish 有效样本量与平滑防爆炸自由度修正 $c_{\text{dof}} \in [1, \sqrt{2}]$；采用半向上取整 $M_{\text{hist}}=\max(1,\lfloor N_{\text{eff}}^{\text{np}}+0.5\rfloor)$ 独立抽取历史水平误差路径并乘性合成剩余 GMV | `BUSINESS_BRIEF.md` v0.4、`PROBLEM_CHARTER_v0.1.md` v0.1、`DATA_CONTRACT.md` v1.4、`EDA_IDENTIFIABILITY_AUDIT.md` v1.1、`STRESS_TEST_AUDIT_RESPONSE.md` v1.0 |
| **v1.7** | 2026-12-29 | 显式确立“在达标约束 $\hat{P}_{\text{hit}} \ge \theta$ 下最大化 GMV”目标；§5 Q3 推荐点升级为 **Max85**（`status_quo_feasible=True` 时 `THROTTLE` 保留中点语义，其余 `THROTTLE`/`SCALE` 执行严格缩放不变的 `Max85` 与 40 步二分及 1-ULP 回退）；新增向后兼容的可选元数据 `Q2Feasibility.l0_feasible_by_scenario`、`ActionCard.scale_hurdles`（1.2x/1.5x），升级 `AuditTrace.spec_version = "1.7"` | v1.6 冻结版、`DATA_CONTRACT.md` v1.4 |
