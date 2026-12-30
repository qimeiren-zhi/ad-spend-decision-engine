# FRONTEND_SPEC.md — 跨境电商费比决策平台前端规格书（v1.0 冻结版）

> **文档状态**：v1.0 冻结版（设计、图表、顶栏、上传流与 SSOT 字段绑定已全部拍板）  
> **更新日期**：2026-12-28  
> **冻结日期**：2026-12-28  
> **上游对齐版本**：`BUSINESS_BRIEF.md` v0.4 · `DATA_CONTRACT.md` v1.4 · `MATH_SPEC.md` v1.7 · `ARCHITECTURE.md` v2.6 · `DEV_TEST_PROTOCOL.md` v1.0  
> **视觉与空间基线**：纯白画布 `#FFFFFF` + 无边框浅灰 `#F5F5F7` Bento 块 + 高对比黑白与克制酸柠绿 `#C2FF47`（5 张卡内的具体图表、交互与字段均以本冻结版为准）

> **治理范围说明**：本文件是前端重构、字段绑定与 QA 验收的唯一事实契约（Single Frontend Contract）。开发阶段严禁擅自加回已剔除的装饰控件、严禁在前端重算业务决策指标或跳过边界态处理。如需新增后端未下发字段，须先向上游提交契约变更评审。

---

## 1. 已确认决策与不可逾越红线（Locked Baseline & Non-Negotiables）

### 1.1 已拍板事项（Locked）

| 决策项 | 已锁定结论 | 说明 |
|---|---|---|
| **视图模式** | **仅保留单视图：5 卡 Bento 决策看板** | 不再保留/维护纵向 Flow 视图 |
| **空间骨架** | **单视图 5 卡 Bento 版面** | 纯白画布 `#FFFFFF` + 无边框浅灰 `#F5F5F7` Bento 块；双行极简顶栏 + 上行 `8:4` + 下行 `4:4:4` |
| **视觉红线** | **高对比黑白 + 克制酸柠绿** | `#C2FF47` 面积占比 ≤ 8%，且**仅配 `#000000` 黑字**（严禁白底亮绿字）；所有数值强制 `tabular-nums` 等宽对齐；动效兼容 `prefers-reduced-motion` |
| **多店与存储** | **浏览器本地多店切换（无后端 SQL）** | 本期采用 `localStorage / IndexedDB` 按 `store_id` 持久化多家上传店铺，顶栏下拉切换（刷新不丢）；未来 v2 无缝对接 PostgreSQL + `TikTokApiAdapter` |
| **顶栏主按钮与徽章** | **纯黑主按钮保留「导出快照」；能力等级人话化** | 最右侧纯黑胶囊点击下载当前 `DecisionSnapshot` JSON；`L0/L1/L2` 显示人话短标（如 `完整模型 · L2`） |
| **上传形态** | **沿用预览版宽幅模态弹窗（校验通过即关）** | 拖拽区 + 店铺名输入 + 标准模板下载 + 自定义大促 CSV + 深色高对比 Tier 3 洁净室拦截卡 |
| **已移除项** | 移除预览版中的纯装饰件与多余折叠项 | 移除顶栏搜索框、底部常驻 Command Dock、上传弹窗内「Sheet 名称 / 日期格式」高级折叠项及底部「切回 Demo」按钮（改由顶栏多店下拉切回 Demo） |

### 1.2 非谈判工程红线（Red Lines）

1. **SSOT 零前端计算**：前端严禁重算 ROI、费比、所需消耗或达标概率；所有业务数值 100% 直读后端 `DecisionSnapshot`（与 `RawCanonicalTable` / `BacktestReport`）。严禁前端通过插值或公式“脑补”后端未输出的未来逐日费比轨迹。
2. **无未来泄漏渲染**：一切历史日度图表必须严格截断在 `date <= meta.decision_date`。
3. **主屏去学术黑话**：主看板面向运营决策，严禁在主画布出现以下禁用词：`WLS`、`MBB`、`Bootstrap`、`Regime A/B/C1/C2`、`Master Inequality`、`Kish N_eff`、`c_dof`、`endogeneity`、`transition lag`。所有统计与审计项统一收归 `EvidenceDrawer`。
4. **诚实边界约束**：
   - `req_plat_roi`（所需平台 ROI）**仅允许出现在 `SCALE`（扩投）项**，严禁在 `STOP` / `THROTTLE` 展示。
   - **L0 确定性态**（`meta.is_deterministic_l0 == true`，含斜率非正降级）严禁显示任何概率百分比、`P10/P50/P90` 或虚假 `0%` 概率条。
5. **零分母安全**：遇到 `fee_ratio == "INF"` 或 `null` 时按规范展示 `∞` 或 `—`，严禁产生 `NaN`。

---

## 2. 整页布局骨架与顶栏控制层设计【已锁定】

### 2.1 整页空间拓扑（桌面端 12 栏）

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ [顶栏 Row 1] Logo · 店铺下拉切换 · 来源 · 完整模型L2 · 在线灯 ── 回测与证据 · EN/中 │
│ [顶栏 Row 2] τ日期下拉 + 放大加粗主标题 ── (FX) · ρ*滑块[6%-30%] · 预算 · 上传 · 导出快照 │
├─────────────────────────────────────────────┬───────────────────────────┤
│                                             │                           │
│        Card 1 (lg:col-span-8 · Bento)       │    Card 2 (col-span-4)    │
│            主视觉 Hero 卡片                  │     酸柠绿柔光 Insight     │
│                                             │                           │
├──────────────────────┬──────────────────────┼───────────────────────────┤
│                      │                      │                           │
│  Card 3 (col-span-4) │  Card 4 (col-span-4) │   Card 5 (col-span-4)     │
│                      │                      │                           │
└──────────────────────┴──────────────────────┴───────────────────────────┘
   弹出层：① 居中宽幅 UploadModal（拖拽 + 店铺名 + 模板下载 + Tier 3 拦截卡）
          ② 右侧滑出 EvidenceDrawer（F2 回测误差 + MAE/RMSE + 审计参数）
          ③ [Phase 2 预留] 右下角圆形 Copilot 轻入口（不占底部常驻 Dock）
```

> 响应式断点：`≥1280px` 完整 `8:4` + `4:4:4`；`768–1279px` 上行堆叠（或 `7:5`）、下行 `2+1`；`<768px` 单列纵向。

### 2.2 顶栏 Row 1（身份、多店切换与全局入口）【已锁定】

| 区域 | 元素 | 锁定行为与文案规则 |
|---|---|---|
| 左侧 | **酸柠绿星爆 Logo** | `32px` 圆形 `#C2FF47` 底 + 纯黑星爆；点击重放全站图表入场动效 |
| 左侧 | **店铺切换下拉胶囊** | 默认选中 `Store_Alpha_SEA · 脱敏演示`；上传新店后自动加入浏览器本地存储（`localStorage/IndexedDB`），支持下拉一键切店（含删除本地上传店入口，不可删除内置 Demo）。v2 演进位：无缝切换至 `GET /stores`（PostgreSQL） |
| 左侧 | **数据来源徽章** | `脱敏演示`（`Demo`） / `已上传`（`Uploaded`） |
| 左侧 | **人话能力等级徽章** | `完整模型 · L2` / `近期数据 · L1` / `样本不足 · L0`（英文：`Full Model · L2` / `Recent · L1` / `Manual · L0`）；悬停显示白话能力说明，绝不只放光秃秃的 `L0/L1/L2` |
| 左侧 | **在线 / 离线指示灯** | 绿点 `在线计算`（Live API） / 琥珀点 `离线快照`（Offline） |
| 右侧 | **「回测与证据」按钮** | 轻边框胶囊，点击滑出右侧 `EvidenceDrawer` |
| 右侧 | **`EN / 中文` 切换** | 默认 `EN`，一键全站切换双语（数值与图表几何不变） |

### 2.3 顶栏 Row 2（核心决策参数控制条）【已锁定】

| 区域 | 元素 | 锁定行为与视觉规格 |
|---|---|---|
| 左侧 | **面包屑 + 决策日期 `τ` 下拉** | 集成在标题上方一行：`Workspaces / 跨境投放 · τ = [日期下拉] · 剩余 X / Y 天`；离线模式自动限定在预生成日期集合 |
| 左侧 | **放大加粗主标题** | `费比决策引擎` / `Fee-Ratio Decision Engine`；**严格放大加粗**：`32px–38px`、`font-bold`、`tracking-[-0.03em]`、`leading-none`、`#000000` |
| 右侧 | **条件显隐手动汇率 `fallback_fx_rate`** | 平时隐藏不占空间；仅在 `meta.fx_calibration.fallback_warning == true` 或校准报错时动态展开琥珀边框胶囊输入框 |
| 右侧 | **目标费比 `ρ*` 滑动块胶囊** | **极简滑块 + `#C2FF47` 黑字数值胶囊**；滑动范围 **`6.0% – 30.0%`**，步长 `0.5%`，两端标 `6%` / `30%`；拖动防抖 `180ms` 调用 `/evaluate` |
| 右侧 | **预算设置弹窗胶囊（选项 A）** | 单一胶囊显示当前口径（如 `预算 · $4,500` / `审批上限 · $1,800` / `预算 · 未确认` + 琥珀提示点）；点击展开紧凑白底浮层，内含 2 个输入口：① `月度软预算额度`（`monthly_budget_quota`，常规按上月 GMV 10%）与 ② `主管审批剩余上限`（`remaining_approved_cap`，硬上限，可选）及 `清空 / 确认应用` 按钮 |
| 右侧 | **「上传数据」胶囊** | `#F5F5F7` 圆角胶囊，点击打开 `UploadModal` |
| 右侧 | **纯黑主按钮「导出快照」** | 极简纯黑胶囊（`#000000` 底 + 白字 `导出快照`，已移除原原型装饰性 `L/M/H` 小圆圈）；点击将当前完整原子 `DecisionSnapshot` 下载为 `.json` 文件（命名含 `store_alias` 与 `decision_date`）并弹出轻量已导出提示 |

### 2.4 外围元素与扩展预留【已锁定】

- **条件全局通知条**：位于顶栏下方，平时高度为 `0`；仅在离线日期吸附、API 报错（带重试按钮）、汇率回退触发时展开 1 行细提示。
- **极简单行页脚**：底部 1 行 muted 小字标注 `脱敏演示 · 数据截至 τ` + 点击可打开证据抽屉的验证边界声明链接。
- **Phase 2 Copilot 预留位**：本期不开发自然语言 Agent，未来如需接入，仅在右下角放置克制的黑色圆形轻触发器并滑出抽屉，严禁使用底部常驻宽条 Dock。

---

## 3. 五张核心 Bento 卡片设计表（5 卡主图表已全部锁定）

> **配额建议**：为维持预览版的通透感，每张卡尽量遵循 **「1 个主结论/主大数 + 1 个主图形或极简表」**，最多 1 层表面反差（避免卡内套多层灰框）。  
> 如需调整某张卡承接的 Q1–Q4 归属或更换图表，请直接在对应表格中勾选或填写。

### Card 1 — 上行左卡（`lg:col-span-8` · Hero 主视觉卡）【已锁定】

| 设计维度 | 已锁定方案 |
|---|---|
| **承接业务问题** | **Q1 当前节奏 + Q2 达标总判** |
| **卡片标题 / Eyebrow** | `MONTHLY FEE-RATIO STATEMENT`（最终双语显示文案待阶段二微调） |
| **核心主大数（1 个为主）** | **当前观测公司费比**（旁挂 Q2 判定胶囊：`FEASIBLE` / `BORDERLINE` / `INFEASIBLE`） |
| **卡片内 Tab / 切换器** | 右侧无边框下划线情景 Tab：`偏自然流 \| 基准 \| 偏广告拉动`（对应内部 `lo \| mid \| hi`，采用运营白话） |
| **主图表选型** | **「左段实测轨迹 + 右段月末区间锚点」双段融合图（全月等距轴 · 零额外留白 · 右轴严格齐平）**：<br>• **紧贴紧凑画布**：去除冗余的顶部区段文字栏（`Actuals` / `Peak day` / `Straight guides`），靠灰区对比与悬浮气泡自然传达语义，图表紧接顶部大 KPI 下方。<br>• **右轴严格齐平**：`1 日 → 月末` 自然日严格等距并铺满整张卡片右边界（与上方情景 Tab 与重放按钮右边缘齐平，无外置 `P90/P50/P10` 缩进栏）；月末胶囊仅在上下留白处标出精炼 `P50`（或 L0 值），悬停胶囊弹出完整 `P90 / P50 / P10`（或 L0 区间）气泡。<br>• **左段（`t ≤ τ` 实测历史区）**：底部 **1 天 1 根真实每日广告花费细竖线脉冲**（高度限图底 ~34%，平销浅灰 `#D3D2D4`，大促日 `#18181B` 顶标 `#C2FF47` 圆点）+ 上部 **黑色累计公司费比单调三次贝塞尔平滑曲线**（精确经过全部实测点、无过冲）。<br>• **分界线与目标线**：决策日 `τ` 竖向虚线分界 + 实测终点黑点；水平虚线目标线 `ρ*` 的 `#C2FF47` 胶囊**固定贴在左 Y 轴刻度位**（隐藏邻近刻度防重叠）。<br>• **右段（`τ → 月末`）**：淡灰底色仅覆盖真实剩余天数；从 `τ` 用**直线虚引**连至月末竖向胶囊（严禁捏造未来逐日费比曲线；不额外绘悬空「现状」幽灵锚点，避免与等距日历轴语义冲突及与 Card 2 底部对比重复）。<br>• **自动双态兼容**：`L1/L2` 画 `[P10, P50, P90]` 胶囊 + `P50` 黑点与达标率 `P_hit`；`L0` 自动隐藏 `P50` 黑点与达标率，退化为确定性区间/单点并标注 `L0 无概率`。 |
| **悬浮焦点注解卡（3px 黑底边）** | 紧凑型纯白底 + 3px 实黑底边浮卡（带轻阴影）浮于图内上方留白带，随 `τ` 位置智能夹紧在 `[X_LEFT, X_RIGHT]` 边界内（绝不溢出右轴）；联动 Card 3 选中动作，不可行时省略 `— left` |
| **特殊备注** | 阶段二回填具体字段绑定路径至第 6 章；左轴专供累计费比（%），底部脉冲图例标注峰值日花费 |

---

### Card 2 — 上行右卡（`lg:col-span-4` · 酸柠绿柔光 Insight 卡）【已锁定】

| 设计维度 | 已锁定方案 |
|---|---|
| **承接业务问题** | **Q2 一句话白话结论 + 关键对比洞察**（文图强绑定，绝不与 Card 4 双口径桥接重复） |
| **轮播结构（`< >` 控制）** | **暂定 3 页轮播**（一页一洞察；后续如觉得第 3 页冗余可直接裁减为 2 页）：<br>• **第 1 页（默认首屏 · Q2 达标稳健性与“救/不救”对比）**：2 行白话结论 + **方案 A：三档假设达标概率竖柱图**（`偏自然流 / 基准 / 偏广告拉动`，纵轴统一 0%–100%）+ 水平虚线「**达标门槛 70% / 30%**」（达标柱 `#000000`，未达标柱浅灰绿）+ 底部双大数 **`维持现状 P50 • 选中动作 P50`**（联动 Card 3）。**L0 态**自动隐藏概率柱与门槛线，改为「三组假设共同安全方案」3 圆点检查条（无概率）。<br>• **第 2 页（经营节奏 · 月内真实 GMV 走势）**：2 行大促/成交节奏白话结论 + **`F3` 细竖线日度 GMV 面积图**（严格 `t ≤ τ`，大促日高亮 `#C2FF47` 圆点）+ 底部双大数 **`累计花费 • 累计 GMV`**。<br>• **第 3 页（预算安全边际，可按需后续裁减）**：2 行预算节奏白话结论（明确用语：**剩余预算优先留给大促日 / 高转化日**，不涉广告组）+ **极简水平预算对比条**（已花费 + 剩余软预算 vs 维持现状预计月末总花费 + 软上限虚线）+ 底部纯预算双大数 **`剩余软预算 • 现状预计剩余花费`**（严禁与费比口径的「停投安全余量」混放）。 |
| **主屏白话红线** | 正式界面禁用 `θ`、`高/低斜率`、`跨假设交集`、`高效率窗` 等术语，统一使用上列运营白话 |
| **特殊备注** | 阶段二回填具体字段绑定路径至第 6 章 |

---

### Card 3 — 下行左卡（`lg:col-span-4`）【已锁定】

| 设计维度 | 已锁定方案 |
|---|---|
| **承接业务问题** | **Q3 能救怎么投（`STOP` 停投 / `THROTTLE` 缩投 / `SCALE` 扩投）** |
| **卡片呈现形式** | **极简 3 行交互对比表**（`全部 \| 可行` 无边框下划线切换，4 列：`动作 · 推荐消耗 · 费比中位 · 状态`） |
| **联动行为** | 点击任意行实时联动 **Card 1 悬浮焦点卡** 与 **Card 2 第 1 页底部对比数** |
| **底部 2 行动态选中详情条** | • **第 1 行（怎么花钱）**：可行消耗区间 `[lo, hi]` + 折合日均花费；**严格红线：仅选中 `SCALE`（扩投）且可行时展示 `所需平台 ROI`**。<br>• **第 2 行（风险/拦截标签）**：采用运营白话胶囊（`停投超 5 天冷启动风险`、`缩投段按预算控费即可，无需盯平台 ROI`、`目标 ROI 较近期需上跳 >20%，易影响放量稳定性`、`超出软预算需主管审批`、`现有预算或 ROI 上限内无法靠扩投达标`、`请先录入可用预算以解锁扩投`、`近期加投未见成交增量，已拦截扩投`）。 |
| **维持现状提醒条** | 当 `status_quo_feasible == false` 且非 `INFEASIBLE` 时，紧凑提示需干预 |
| **L0 手动滑块安放位置** | 仅 `meta.is_deterministic_l0 == true` 时在本卡底部展开（调节无广告基础日均 GMV 与单位广告增量 GMV） |
| **特殊备注** | 阶段二回填具体字段绑定路径至第 6 章 |

---

### Card 4 — 下行中卡（`lg:col-span-4`）【已锁定】

| 设计维度 | 已锁定方案 |
|---|---|
| **承接业务问题** | **Q1 双口径桥接拆解（平台侧 ROI → 公司考核费比）** |
| **主图表选型** | **3 阶无损 `F9` 横档瀑布图**（严格对齐乘性口径定义，100% 精确闭环、零后端契约改动）：<br>• **柱 1（起点）**：`平台反推费比`（`1 / obs_plat_roi`）<br>• **柱 2（净折算阶梯）**：`口径综合偏差`（精确净差值，旁标综合折算系数 `κ = obs_kappa`；自然流极强店自动向下呈负阶梯）<br>• **柱 3（终点）**：`公司考核费比`（`obs_fee_ratio`） |
| **辅助信息展示** | 卡片底部页脚展示：`平台补贴 ŝ`（`recent_subsidy_factor_s`，推高方向）· `归因占比 â`（`recent_attr_share_a`，拉低方向）· `成对覆盖天数`（`paired_coverage_days / obs_total_days`，`paired < total` 时高亮提示） |
| **特殊备注** | 不做无唯一解的 4 阶相加拆分；阶段二回填具体字段绑定路径至第 6 章 |

---

### Card 5 — 下行右卡（`lg:col-span-4`）【已锁定】

| 设计维度 | 已锁定方案 |
|---|---|
| **承接业务问题** | **Q4 救不了怎么转（冲 GMV 蓄水与大促倾斜日度预算分配）** |
| **顶部 KPI 指标** | `已确认可用额度`（`approved_budget_cap`）+ `GMV 目标达成率`（基准，`target_gmv_progress_mid`） |
| **主图表选型** | **`L3` 大促倾斜日度棒棒糖图**（直读 `daily_allocation_plan`，竖线高度 = 每日建议花费，大促加权日顶标 `#C2FF47` 圆点与峰值标注；不画无依据的双向误差须线） |
| **底部摘要区** | **3 档情景 GMV / 费比紧凑摘要表**（3 行 × 3 列：`偏自然流 / 基准 / 偏广告拉动`，高亮基准行；移除预览版重复的上传按钮） |
| **触发与锁定态** | • Q2 为 `INFEASIBLE` 时打上 `#C2FF47` 推荐蓄水徽标。<br>• Q2 可行时常态弱化显示（注明“若放弃当月费比目标可参考”）。<br>• 命中 `blocked_reason`（未确认预算或零增量）时，图表区切换为极简锁定卡 + 一键聚焦预算输入框 CTA。 |
| **特殊备注** | 阶段二回填具体字段绑定路径至第 6 章 |

---

## 4. 次级视图设计（上传弹窗 & 方法论证据抽屉）【已锁定】

### 4.1 数据上传与校验弹窗（`UploadModal`，沿用预览版宽幅弹窗）

**已锁定功能与交互流**：
1. **拖入 `.xlsx / .csv` 原始日度表区域** + **「下载标准模板 CSV」链接**（方便首次上传对齐标准列名）；
2. **「店铺名称（`store_id`）」输入框**：默认自动截取所选文件名（去扩展名），允许运营手动修改；
3. **币种口径**（本币 / 广告币）与 **国家大促日历预设下拉**（`VN / TH / ID / US`）+ 可选 **「自定义大促 CSV 上传」**；
4. **精简剔除项**：**不保留**「Sheet 名称」「日期格式（自动/MDY/DMY）」高级折叠项；**不保留**弹窗底部「一键切回脱敏 Demo 数据」按钮（统一经由顶栏店铺下拉切换回 `Store_Alpha_SEA · 脱敏演示`）；
5. **校验通过即关闭刷新**：调用 `/validate` 校验成功后，**不额外停留预览确认步骤**，直接关闭弹窗、将该店铺 `{ table, policy }` 写入浏览器本地存储（`localStorage / IndexedDB`）并立即切换激活刷新 5 卡看板；
6. **失败 / 洁净室拦截态**：若触发旧原型脏表拦截（HTTP 422 `TIER3_SHEET_FORBIDDEN`），留在弹窗内展示**深色高对比（`#18181B`）洁净室拦截卡**——主标题使用运营白话「检测到旧测算原型表，已拦截导入」，说明须仅导出原始日度明细列后重试，角落附小字技术码 `TIER3_SHEET_FORBIDDEN`。

### 4.2 方法论与回测证据抽屉（`EvidenceDrawer`）【已锁定】

| 抽屉内子模块 | 锁定内容 | 状态 |
|---|---|---|
| **F2 同条件滚动回测误差折线图** | `Baseline 0 / Baseline 1 / Proposed v1.6` 误差曲线（点击可重放动效，空心点标 L0 触发原点） | 已锁定 |
| **MAE / RMSE 对比表** | 同一批非 L0 公共评估原点汇总（高亮 `Proposed` 行） | 已锁定 |
| **L0 触发原点单列说明** | 明确标注触发 L0 的日期，绝不混入非 L0 误差均值 | 已锁定 |
| **技术审计参数键值表** | `spec_version`、`bootstrap_B`、`block_length_L`、`wls_half_life_days`、`mbb_n_eff`、`mbb_dof_scale`、`fx_calibration` 等全部 `audit_trace` 字段 | 已锁定 |
| **单店单月验证边界声明** | 诚实披露单店单月验证、跨月切换滞后与观测内生性说明 | 已锁定 |

---

## 5. 交互联动、边界态与双语规范【已锁定】

### 5.1 交互联动矩阵

| 用户操作 | 是否请求后端 | 预期联动范围 |
|---|---|---|
| 切换顶栏本地店铺下拉 | 是（切入新店后调 `/evaluate`） | 整页切换 `table`、`policy`、`store_alias`、可用日期与 5 卡数据 |
| 切换决策日期 `τ` | 是（`/evaluate`） | 原子刷新全部 5 卡 + 证据抽屉当前快照参数 |
| 拖动目标费比 `ρ*` 滑块（`6%–30%`） | 是（防抖 `180ms`） | 原子刷新全部 5 卡 |
| 确认预算弹窗（软预算 / 审批上限） | 是（`/evaluate`） | 原子刷新预算状态、Q2 结论、Q3 扩投锁与 Q4 门禁 |
| 提交 L0 手动滑块 `(g0, m)` | 是（`/evaluate`） | 重算确定性区间、交集判定、Q3 与 Q4 |
| 点击「导出快照」 | 否（前端本地） | 下载当前 `DecisionSnapshot` `.json` 文件并弹轻量 toast |
| 切换情景 Tab（`偏自然流 \| 基准 \| 偏广告拉动`） | 否（前端本地） | 联动 Card 1 区间/焦点与 Card 3/5 主情景高亮 |
| 点击 Card 3 某动作行 | 否（前端本地） | 切换选中行并更新 Card 1 悬浮焦点卡 + Card 2 第 1 页右侧对比数 + Card 3 底部 2 行详情条 |
| 切换 Card 2 轮播 / 点击图表重放动效 | 否（前端本地） | 仅更新对应卡片视图 |
| 切换 `EN / 中文` | 否（前端本地） | 全站文案与枚举切换（保持数值不变） |

### 5.2 七大边界态兜底表

| 边界态 | 触发条件 | 锁定 UI 行为 |
|---|---|---|
| **1. L0 确定性 / 斜率非正降级** | `meta.is_deterministic_l0 == true` | 隐藏所有概率与 `P10/P50/P90`，改显确定性区间与「三组假设共同安全方案」圆点检查；Card 3 底部自动展开 `L0SliderPanel` |
| **2. 未确认预算态** | `budget_state.budget_confirmed == false` | 顶栏预算胶囊亮琥珀点；Card 3 扩投置灰带锁标签；Card 5 显示极简锁定卡 + 一键打开/聚焦顶栏预算弹窗 CTA |
| **3. 离线静态快照回退态** | 后端不可达 / 静态演示托管 | 顶栏显示琥珀离线灯；仅开放预生成日期与快捷 `ρ*` 档位；禁用上传与 L0 实时滑块并说明原因 |
| **4. 汇率异常回退态** | `fx_calibration.fallback_warning == true` | 显示单行通知条并在顶栏 Row 2 动态展开手动汇率输入框 |
| **5. 成对覆盖天数不足** | `q1.paired_coverage_days < q1.obs_total_days` | 在 Card 4 双口径桥接卡页脚高亮提示 `X/Y 天` |
| **6. 零分母 / 极端值** | `fee_ratio == "INF"` 或 `null` | 显示 `∞` 或 `—`，绝不显示 `NaN` 或图表塌陷 |
| **7. 月末 0 剩余天 / 空计划** | `daily_allocation_plan == []`（注：契约当前约束 `remaining_days >= 1`） | Card 5 图表区显示优雅空态占位文案 |
| **8. 月末已结案复盘态（`H = 0`）** | 选中该自然月最后一天（调用只读 `POST /month-end-summary`，不修改 `POST /evaluate`） | 上传完整月时默认落在该日；顶栏显示 `本月已结案 · X / X 天` 与 `已结案 · 终值`；Card 1 铺满全月实测脉冲与平滑曲线（无灰区/虚引线/预测胶囊）；Card 2 切为最终实际 vs 目标对比条（零概率柱）；Card 3 与 Card 5 切为干净结案复盘卡（含一键切回月中复盘按钮）；Card 4 保留全月 3 阶 F9 瀑布图 |

### 5.3 双语与数值格式约定

| 数据类型 | 锁定格式 |
|---|---|
| 费比（`fee_ratio`） | 百分比保留 1 位小数（如 `11.5%`） |
| 概率（`p_hit`） | 百分比整数（主图与标签如 `96%`）或详情区 1 位小数 |
| 金额 | 按 `display_currency` / `local_currency` 自动千分位；图内标签用紧凑缩写（`K`/`M`） |
| ROI / 倍率（`κ`） | 保留 2 位小数并附 `×`（如 `9.46×`） |
| 默认语言 | `EN`（一键切换 `ZH`），重点检查英文长标签与大标题在 `1280px` 下不溢出挤压 |

### 5.4 全 5 卡图表动效规格（v1.2 · 对齐 `lieflat-charts` 节奏）

- **通用机制（`useChartReveal(durationMs, triggerKey)`）**：
  - 首次进入视口自动播放（`IntersectionObserver`，threshold `0.12`）；
  - 切换决策日 `τ`、切换店铺、上传新数据、切换情景 / 轮播页时，通过 `triggerKey` 自动重播；
  - 点击顶栏左上角酸柠星爆 Logo 通过 `replayTick` 一键重播全 5 卡；点击单张图表 SVG 可就地重播；
  - 严格遵守 `@media (prefers-reduced-motion: reduce)` 无障碍降级（系统关闭动画时直接落终态）。

| 卡片 | 动效编排与时长 | 关键细节 |
|---|---|---|
| **Card 1（Hero 主图 · 三段式叙事）** | 总时长 `~880ms`：<br>① `0ms → 500ms` 历史绘制<br>② `460ms → 640ms` 端点弹出<br>③ `500ms → 880ms` 预测展开 | ① 底部每日广告花费脉冲按自然日从左到右波浪长高（`~15ms/天` stagger），同步累计费比曲线用 **`0.5s`（`500ms`）** 顺滑笔触从 1 日逐日描至 `τ`（`pathLength=1` + `stroke-dashoffset: 1 → 0`）；② 大促节点与 `τ` 终点圆点 `.pop` 弹出、实测标签渐显；③ 右侧直线虚引由 `τ` 向月末伸展，月末锚点胶囊与悬浮焦点卡平滑浮现（月末结案态则整月曲线 `0.5s` 一笔贯通 + 终点达标圆点弹出） |
| **Card 2（Insight 柔光卡）** | 翻页即重播（`~900ms–1150ms`） | 第 1 页：三档达标概率柱自底向上错峰生长（`100ms` stagger）+ 达标门槛虚线横向划出（L0 态三圆点错峰弹出；结案态实际横条横向拉伸 + 目标竖线落位）；第 2 页：F3 日度 GMV 发丝按天升起（`~15ms/天`）+ 顶边轮廓描线 + 大促/峰值点弹出；第 3 页：预算双横条错峰平滑横向拉伸 + 软上限竖线落位 |
| **Card 3（Q3 动作对比表）** | 行入场 `380ms` / 详情切换 `240ms` | 3 行动作错峰轻滑入场（`60ms` stagger），点击切换选中行时底部 2 行详情条柔和滑入过渡 |
| **Card 4（F9 横档瀑布）** | 总时长 `~900ms` | 三列横档按「平台反推 → 口径偏差 → 公司费比」依次自底向上连续透明度平滑渐入（每列 `120ms` 错峰，消除布尔瞬显闪烁）+ 列间水平虚线连桥顺次绘出 |
| **Card 5（Q4 蓄水 L3 棒棒糖图）** | 总时长 `~1150ms` | 接通全局 `replayTick` 与 `triggerKey`，逐日错峰升柱（`~18ms/天`）+ 顶端圆点弹出 + 峰值标签渐显 |

---

## 6. 逐卡 SSOT 字段绑定总表【已冻结】

> **说明**：下表每条路径均 1:1 核验自 **附录 A**（`src/schemas/snapshot.py`、`data_contract.py`、`backtest.py`）。前端仅做格式化、枚举人话映射与图形绘制，**严禁重算业务决策值**。  
> **透明注记**：Card 1 左段历史轨迹（`t ≤ τ`）使用 `RawCanonicalTable.rows[]`（严格 `date <= meta.decision_date`）并按同一校准汇率 `meta.fx_calibration.rate_local_per_ad` 换算日花费与累计费比，确保末点与 `q1_status.obs_spend / obs_gmv / obs_fee_ratio` 一致；如后续需要极致零算术纯度，可向上游申请补充 `obs_daily_series` 字段。

| 卡片 / 视图 | 视觉槽位 | 绑定契约路径（源自附录 A） | 格式化 / 显示规则 | 边界态降级（L0 / 锁定 / 缺失） |
|---|---|---|---|---|
| **顶栏 Row 1** | 店铺切换下拉 | `meta.store_alias` + 本地多店表 `store_id` | 显示别名，支持下拉切换与删除本地店 | 内置 Demo 不可删除 |
| **顶栏 Row 1** | 数据来源徽章 | `meta.is_anonymized_demo` | `true` → `脱敏演示`；`false` → `已上传` | — |
| **顶栏 Row 1** | 能力等级徽章 | `meta.capability_tier` · `meta.l0_reason` | 人话短标：`完整模型 · L2` / `近期数据 · L1` / `样本不足 · L0` | `L0` 悬停展示 `l0_reason` 白话说明 |
| **顶栏 Row 2** | 决策日 `τ` 与剩余天 | `meta.decision_date` · `meta.remaining_days` · `meta.month_total_days` | `YYYY-MM-DD` · `剩余 X / Y 天` | 离线态限定预生成日期集合 |
| **顶栏 Row 2** | 目标费比 `ρ*` 滑块 | `q1_status.target_fee_ratio`（写入 `policy.target_fee_ratio`） | `6.0% – 30.0%`（step `0.5%`），1 位小数 `%` | 防抖 `180ms` 调用 `/evaluate` |
| **顶栏 Row 2** | 预算弹窗胶囊 | `meta.budget_state.monthly_budget_quota` · `remaining_soft_budget` · `effective_search_cap` · `budget_confirmed`（写入 `policy.monthly_budget_quota` / `remaining_approved_cap`） | 显示生效额度；整数千分位币种 | `budget_confirmed == false` 亮琥珀点 `预算 · 未确认` |
| **顶栏 Row 2** | 手动汇率框（条件） | `meta.fx_calibration.fallback_warning` · `rate_local_per_ad`（写入 `policy.fallback_fx_rate`） | 仅告警时展开 | 正常态隐藏 |
| **顶栏 Row 2** | 导出快照按钮 | 完整 `DecisionSnapshot` 对象 | 下载 `<store_alias>_<decision_date>.json` | 无快照时禁用 |
| **Card 1（Hero）** | 主大数 & 判定胶囊 | `q1_status.obs_fee_ratio` · `q2_feasibility.verdict` | 费比 1 位小数；三态白话胶囊 | `"INF"` → `∞`，`null` → `—` |
| **Card 1（Hero）** | 情景 Tab | `q2_feasibility.active_scenario`（切换本地 `lo \| mid \| hi`） | `偏自然流 \| 基准 \| 偏广告拉动` | `L0` 单点时提示为手动假设 |
| **Card 1（Hero）** | 左段历史脉冲与平滑曲线 | `RawCanonicalTable.rows[]`（`date <= meta.decision_date`：`date`、`spend_ad`、`spend_other_ad`、`gmv_local`、`is_promo`）+ `meta.fx_calibration.rate_local_per_ad` | 1 天 1 脉冲限制底部 30%–35%；大促标 `#C2FF47` 圆点；累计费比用单调三次贝塞尔曲线 | 严格截断 `date <= τ`；零 GMV 日不画 NaN 点 |
| **Card 1（Hero）** | 右段目标线与月末锚点 | `q1_status.target_fee_ratio` · `q1_status.status_quo.{fee_ratio_p10, p50, p90, deterministic_fee_ratio_range}` · `q3_actions.actions[sel].{fee_ratio_p10, p50, p90, deterministic_fee_ratio}` | `L1/L2` 画竖向 `[P10, P50, P90]` 胶囊 + `P50` 黑点（选中可行动作时直显该动作落点，否则回退现状锚点） | **`L0` 态隐藏 `P50` 黑点与达标率**，改绘 `deterministic_*` 区间/单点 |
| **Card 1（Hero）** | 悬浮焦点注解卡 | `q3_actions.actions[sel]`（`action_type`、`recommended_rem_spend`、`p_hit`、`fee_ratio_p10/p50/p90`、`deterministic_fee_ratio`） | 白底 + 3px 黑底边；金额紧凑缩写 | `L0` 态标 `L0 无概率`；不可行时显不可行提示 |
| **Card 2 · P1** | 2 行结论标题 | `q2_feasibility.verdict` · `q2_feasibility.reason_code` | 映射运营白话短句 | `L0` 映射 `L0_*` 原因文案 |
| **Card 2 · P1** | 三档达标概率柱图 | `q2_feasibility.p_hit_all_by_scenario.{lo, mid, hi}` · `active_threshold_theta` | 纵轴 `0%–100%`；水平虚线标 `达标门槛 XX%`（禁用 `θ`） | **`L0` 态隐藏柱图与门槛线**，改用 `l0_common_feasible` 渲染 3 圆点检查条 |
| **Card 2 · P1** | 底部双大数 | `q1_status.status_quo.fee_ratio_p50` · `q3_actions.actions[sel].fee_ratio_p50` | `维持现状 • 选中动作`（中黑点分隔） | `L0` 态读 `deterministic_fee_ratio_range` 与 `deterministic_fee_ratio` |
| **Card 2 · P2** | F3 日度 GMV 面积图 | `RawCanonicalTable.rows[]`（`date <= meta.decision_date`：`date`、`gmv_local`、`is_promo`） | 严格 `t ≤ τ`，高亮大促日圆点 | 无数据时显占位 `—` |
| **Card 2 · P2** | 底部双大数 | `q1_status.obs_spend` · `q1_status.obs_gmv` | 紧凑金额（`display_currency`） | — |
| **Card 2 · P3** | 水平预算对比条 | `q1_status.obs_spend` · `meta.budget_state.remaining_soft_budget` · `meta.budget_state.monthly_budget_quota` · `q1_status.status_quo.rem_spend_plan` | 已花 + 剩余软预算 vs 维持现状预计月末总花费 + 软上限虚线 | 未设 `monthly_budget_quota` 时按未确认态弱化虚线 |
| **Card 2 · P3** | 底部纯预算双大数 | `meta.budget_state.remaining_soft_budget` · `q1_status.status_quo.rem_spend_plan` | `剩余软预算 • 现状预计剩余花费` | **严禁混入 `stop_headroom_delta0_mid`** |
| **Card 3（Q3）** | 3 行交互表 + 筛选 Tab | `q3_actions.actions[]`（`action_type`、`recommended_rem_spend`、`fee_ratio_p50`、`deterministic_fee_ratio`、`feasible`） | `全部 \| 可行` 切换；4 列（`动作 · 推荐消耗 · 费比中位 · 状态`） | `L0` 读 `deterministic_fee_ratio`；不可行置灰 |
| **Card 3（Q3）** | 维持现状干预提示条 | `q3_actions.status_quo_feasible` · `q2_feasibility.verdict` | 仅 `false && verdict !== "INFEASIBLE"` 时显示 | 达标或全不可救时隐藏 |
| **Card 3（Q3）** | 底部 2 行动态详情条 | `q3_actions.actions[sel]`（`rem_spend_lo`、`rem_spend_hi`、`daily_spend_avg`、`req_plat_roi`、`friction_flags`） | 第 1 行区间+日均；**`req_plat_roi` 严格仅在 `SCALE` 可行时展示**；第 2 行白话摩擦胶囊 | 不可行时第 1 行说明受限原因 |
| **Card 3（Q3）** | L0 手动滑块面板 | `meta.is_deterministic_l0` · `meta.l0_slider_reference`（写入 `overrides.l0_manual_scenarios`、`l0_reference_daily_spend`） | 仅 `L0` 态展开 | 离线模式禁用并说明需在线 API |
| **Card 4（Q1）** | 3 阶无损 F9 瀑布图 | `q1_status.obs_plat_roi` · `q1_status.obs_kappa` · `q1_status.obs_fee_ratio` | 柱 1 `1 / obs_plat_roi` → 柱 2 净折算阶梯（标 `κ`）→ 柱 3 `obs_fee_ratio` | 缺 `obs_plat_roi` 时退化显示 `—` |
| **Card 4（Q1）** | 底部辅标页脚 | `q1_status.recent_subsidy_factor_s` · `recent_attr_share_a` · `paired_coverage_days` · `obs_total_days` | 注明补贴推高 / 归因拉低方向 | `paired_coverage_days < obs_total_days` 高亮琥珀提醒 |
| **Card 5（Q4）** | 顶部 KPI + 触发徽标 | `q4_pivot.approved_budget_cap` · `target_gmv_progress_mid` · `trigger_mode` · `triggered` | `INFEASIBLE` 时亮 `#C2FF47` 推荐蓄水徽标 | 未设目标 GMV 时达成率显 `—` |
| **Card 5（Q4）** | L3 日度棒棒糖图 | `q4_pivot.daily_allocation_plan[]`（`date`、`psi`、`spend`） | 竖线 = 每日花费；`psi > 1.05` 大促日顶标 `#C2FF47` 圆点 | 命中 `q4_pivot.blocked_reason` 时切极简锁定卡 + 聚焦预算弹窗 CTA；空列表显占位文案 |
| **Card 5（Q4）** | 底部 3 档摘要表 | `q4_pivot.projections_by_scenario.{lo, mid, hi}`（`gmv_p10/p90`、`fee_ratio_p50`、`gmv_deterministic`、`fee_ratio_deterministic`）· `primary_scenario` | 3 行 × 3 列（`偏自然流/基准/偏广告拉动`），高亮 `mid` 行 | `L0` 仅读 `*_deterministic` |
| **UploadModal** | 上传校验与拦截卡 | `/validate` 表单（`file`、`store_id`、`local_currency`、`ad_currency`、`promo_preset`、`promo_file`）+ `TIER3_SHEET_FORBIDDEN` 错误体 | 通过即关窗写入本地多店并刷新 | HTTP 422 留窗渲染 `#18181B` 白话拦截卡 + 技术码小字 |
| **EvidenceDrawer** | 回测图 / 对比表 / 审计表 | `BacktestReport`（`origin_results[]`、`summary`、`evaluated_non_l0_origins`、`l0_trigger_origins`）+ `audit_trace` + `meta.fx_calibration` | F2 误差曲线 + MAE/RMSE 表 + 2 列审计键值表 | `l0_trigger_origins` 单独标注 |

---

## 7. 交付前 QA 验收清单（Definition of Done）

1. **SSOT 零重算核验**：确认前端未包含任何费比、ROI、推荐消耗、概率或未来逐日曲线的自算逻辑（仅 Card 1 左段严格 `t ≤ τ` 历史轨迹使用同一 `fx_calibration.rate_local_per_ad` 换算）。
2. **无未来泄漏核验**：任意切换 `decision_date = τ`，确认 Card 1 左段与 Card 2 第 2 页绝不渲染 `date > τ` 的数据点。
3. **单视图 5 卡拓扑核验**：确认已移除旧 Flow 视图切换器、顶栏搜索框与底部常驻 Command Dock；桌面端 `≥1280px` 完整呈现 `8:4` + `4:4:4`。
4. **视觉与对比度红线**：纯白画布 `#FFFFFF` + 无边框 `#F5F5F7` 块；`#C2FF47` 面积 ≤ 8% 且仅配 `#000000` 黑字；全站数值启用 `tabular-nums`；尊重 `prefers-reduced-motion`。
5. **主屏去黑话检查**：确认主看板无 `WLS`、`MBB`、`Regime`、`θ`、`高/低斜率`、`跨假设交集`、`搜索上限`、`边际斜率非正`、`高效率窗` 等术语；所有风险标签均为运营白话。
6. **硬性业务约束检查**：确认 `req_plat_roi` **仅在 `SCALE` 可行时展示**；确认 Card 2 第 3 页**未混入 `stop_headroom_delta0_mid`**。
7. **顶栏规格验收**：放大加粗主标题（`32px–38px font-bold`）、`6.0%–30.0%` 目标费比滑块、预算设置双口弹窗、`完整模型 · L2` 人话徽章、本地多店下拉切换与「导出快照」JSON 下载均正常工作。
8. **上传流验收**：包含「店铺名称」输入框（默认截取文件名）、「下载标准模板 CSV」、自定义大促 CSV；已移除高级折叠项与「切回 Demo」按钮；校验通过即关窗刷新；Tier 3 脏表正确触发深色拦截卡。
9. **7 大边界态走查**：逐一验证 L0 态（零概率 + 手动滑块展开）、未确认预算锁定态、离线静态回退态、FX 回退框显隐、部分成对覆盖高亮、零分母 `∞`/`—` 及空计划占位。
10. **联动一致性验收**：切换情景 Tab、点击 Card 3 行，确认 Card 1 焦点卡/月末锚点与 Card 2 第 1 页底部对比数同步一致，无数字打架。
11. **证据抽屉完整性**：`EvidenceDrawer` 内 F2 回测图、MAE/RMSE 表、L0 触发原点说明、全部 `audit_trace` 字段及验证边界声明齐全。
12. **双语与响应式验收**：默认英文 `EN` 与切换中文 `ZH` 在 `1440px`、`1280px` 及移动端 `<768px` 下无溢出截断与重叠。

---

## 附录 A：后端真实可用字段菜单（SSOT Field Menu）

以下字段 1:1 摘录自 `src/schemas/snapshot.py`、`src/schemas/data_contract.py` 与 `src/schemas/backtest.py`，供第 2 步“点菜式”选用。**任何未列入本附录的衍生指标（如未来逐日费比线、相加式补贴/归因绝对差值），前端严禁自行计算；若确需展示，须先向上游提交契约补丁需求。**

### A.1 `DecisionSnapshot.meta`（全局元信息与状态）

| 字段路径 | 人话业务含义 | 类型 / 枚举 | 备注与红线 |
|---|---|---|---|
| `meta.store_alias` | 匿名化/显示用店铺名 | `str` | |
| `meta.decision_date` | 当前决策日 `τ` | `date` | 历史图严格 `<= τ` |
| `meta.month_total_days` | 当月总天数 | `int` (28–31) | |
| `meta.remaining_days` | 当月剩余天数 | `int` (≥1) | |
| `meta.capability_tier` | 模型数据能力等级 | `"L0" \| "L1" \| "L2"` | |
| `meta.is_deterministic_l0` | 是否处于 L0 确定性模式 | `bool` | `true` 时禁用所有概率展示 |
| `meta.l0_reason` | 触发 L0 的原因 | `"INSUFFICIENT_NON_PROMO_DAYS" \| "ZERO_SPEND_VARIATION" \| "NON_POSITIVE_SLOPE" \| null` | |
| `meta.display_currency` / `local_currency` | 展示币种（广告侧）/ 本币 | `str` (如 `USD`/`VND`) | |
| `meta.fx_calibration.rate_local_per_ad` | 当前校准汇率 | `float > 0` | |
| `meta.fx_calibration.method` | 汇率来源方式 | `"SAME_CURRENCY" \| "ROBUST_MEDIAN_NATIVE" \| "FALLBACK_PREV_MONTH" \| "FALLBACK_USER_RATE"` | |
| `meta.fx_calibration.valid_days_used` | 汇率校准有效天数 | `int >= 0` | |
| `meta.fx_calibration.fallback_warning` | 是否触发回退告警 | `bool` | `true` 时展开手动汇率框 |
| `meta.budget_state.monthly_budget_quota` | 月度软预算总额度 | `float \| null` | |
| `meta.budget_state.remaining_soft_budget` | 剩余软预算额度 | `float >= 0` | |
| `meta.budget_state.effective_search_cap` | 当前生效搜索上限 | `float >= 0` | |
| `meta.budget_state.budget_confirmed` | 预算是否已确认 | `bool` | `false` 时触发未确认锁定态 |
| `meta.budget_state.scale_locked_by_unconfirmed_budget` | 扩投是否因未确认预算被锁 | `bool` | |
| `meta.l0_slider_reference` | L0 滑块参考锚点 | `{ g_bar_w, s_bar_w, m_range: [lo, hi] } \| null` | |
| `meta.is_anonymized_demo` | 是否脱敏演示数据 | `bool` | |

### A.2 `DecisionSnapshot.q1_status`（现状节奏与双口径桥接）

| 字段路径 | 人话业务含义 | 类型 / 枚举 | 备注与红线 |
|---|---|---|---|
| `q1_status.obs_spend` | 截至 `τ` 累计广告花费 | `float >= 0` | |
| `q1_status.obs_gmv` | 截至 `τ` 累计全店 GMV | `float >= 0` | |
| `q1_status.obs_fee_ratio` | 截至 `τ` 公司实际费比 | `float \| "INF" \| null` | 需做零分母安全显示 |
| `q1_status.target_fee_ratio` | 目标费比 `ρ*` | `float > 0` | |
| `q1_status.paired_coverage_days` | 平台+经营双侧齐备天数 | `int >= 0` | `< obs_total_days` 需提示 |
| `q1_status.obs_total_days` | 当月截至 `τ` 观测总天数 | `int >= 0` | |
| `q1_status.obs_plat_roi` | 截至 `τ` 平台侧 ROI | `float \| null` | |
| `q1_status.obs_kappa` | 综合口径折算系数 `κ` | `float \| null` | 乘性折算系数 |
| `q1_status.recent_subsidy_factor_s` | 近期平台补贴因子 `ŝ` | `float \| null` | |
| `q1_status.recent_attr_share_a` | 近期广告归因占比 `â` | `float ∈ [0,1] \| null` | |
| `q1_status.status_quo.rem_spend_plan` | 维持现状预计剩余花费 | `float >= 0` | |
| `q1_status.status_quo.fee_ratio_p10 / p50 / p90` | 维持现状月末费比区间 | `float \| "INF" \| null` | **L0 态严格为 `null`** |
| `q1_status.status_quo.deterministic_fee_ratio_range` | L0 维持现状确定性费比区间 | `[val \| null, val \| null] \| null` | 仅 L0 态使用 |
| `q1_status.status_quo.p_hit` | 维持现状达标概率 | `float ∈ [0,1] \| null` | **L0 态严格为 `null`** |

### A.3 `DecisionSnapshot.q2_feasibility`（达标可行性总判）

| 字段路径 | 人话业务含义 | 类型 / 枚举 | 备注与红线 |
|---|---|---|---|
| `q2_feasibility.verdict` | 达标总判 | `"FEASIBLE" \| "BORDERLINE" \| "INFEASIBLE"` | |
| `q2_feasibility.active_threshold_theta` | 当前判定概率阈值 `θ` | `float ∈ [0,1] \| null` | L0 为 `null` |
| `q2_feasibility.active_scenario` | 当前激活主情景 | `"lo" \| "mid" \| "hi" \| null` | |
| `q2_feasibility.p_hit_soft_base` | 软预算基准情景达标概率 | `float ∈ [0,1] \| null` | L0 为 `null` |
| `q2_feasibility.p_hit_all_by_scenario` | 三档斜率情景达标概率字典 | `{ lo, mid, hi } \| null` | L0 为 `null` |
| `q2_feasibility.best_p_hit_all` | 最佳情景达标概率 | `float ∈ [0,1] \| null` | L0 为 `null` |
| `q2_feasibility.l0_common_feasible` | L0 跨情景交集是否可行 | `bool \| null` | 仅 L0 态使用 |
| `q2_feasibility.master_regime_by_scenario` | 内部求解分域码 | `{ lo, mid, hi }` (`"A" \| "B" \| "C1" \| "C2"`) | **主屏禁显字母代号**，仅可作内部逻辑或抽屉审计 |
| `q2_feasibility.stop_headroom_delta0_mid` | 停投基准余量 | `float` | 可为负 |
| `q2_feasibility.guardrail` | 扩投护栏信息 | `{ high_spend_kappa, high_spend_plat_roi, roi_guard_cap }` | |
| `q2_feasibility.reason_code` | 判定原因枚举 | `FEASIBLE_WITHIN_SOFT_BUDGET` / `BORDERLINE_SENSITIVE_OR_APPROVAL_NEEDED` / `INFEASIBLE_ALL_SCENARIOS` / `L0_COMMON_FEASIBLE` / `L0_PARTIAL_SCENARIO_FEASIBLE` / `L0_INFEASIBLE` | 须映射为运营白话文案 |

### A.4 `DecisionSnapshot.q3_actions`（三类投放动作对比）

| 字段路径 | 人话业务含义 | 类型 / 枚举 | 备注与红线 |
|---|---|---|---|
| `q3_actions.effective_scenario` | 动作表对应主情景 | `"lo" \| "mid" \| "hi" \| null` | |
| `q3_actions.status_quo_feasible` | 维持现状是否已可达成目标 | `bool` | 控制干预提示条显隐 |
| `q3_actions.actions[].action_type` | 动作类型 | `"STOP" \| "THROTTLE" \| "SCALE"` | 固定 3 项 |
| `q3_actions.actions[].feasible` | 该动作是否可行 | `bool` | |
| `q3_actions.actions[].rem_spend_lo / hi` | 剩余总花费可行区间 | `float \| null` | |
| `q3_actions.actions[].recommended_rem_spend` | 推荐剩余总花费 | `float \| null` | |
| `q3_actions.actions[].daily_spend_avg` | 折合日均建议花费 | `float \| null` | |
| `q3_actions.actions[].req_plat_roi` | 所需平台 ROI | `float \| null` | **红线：仅在 `SCALE` 展示** |
| `q3_actions.actions[].fee_ratio_p10 / p50 / p90` | 预计月末费比区间 | `float \| "INF" \| null` | L0 态为 `null` |
| `q3_actions.actions[].deterministic_fee_ratio` | L0 确定性预计费比 | `float \| "INF" \| null` | 仅 L0 态使用 |
| `q3_actions.actions[].p_hit` | 该动作达标概率 | `float ∈ [0,1] \| null` | L0 态为 `null` |
| `q3_actions.actions[].friction_flags` | 业务摩擦风险标签列表 | `COLD_START_RISK_GT_5D` / `LOW_SPEND_NO_ROI_GUARDRAIL` / `SCALE_BLOCKED_ZERO_SLOPE` / `SCALE_LOCKED_UNCONFIRMED_BUDGET` / `EXCEEDS_SEARCH_CAP` / `EXCEEDS_SOFT_BUDGET_APPROVAL_REQUIRED` / `ROI_JUMP_GT_20PCT_RISK` | 须映射为短胶囊白话 |

### A.5 `DecisionSnapshot.q4_pivot`（转向冲 GMV 蓄水计划）

| 字段路径 | 人话业务含义 | 类型 / 枚举 | 备注与红线 |
|---|---|---|---|
| `q4_pivot.triggered` | 是否已触发转向 | `bool` | |
| `q4_pivot.trigger_mode` | 触发模式 | `"AUTO_INFEASIBLE" \| "OPTIONAL_IF_ABANDON_RATIO" \| "NOT_TRIGGERED"` | |
| `q4_pivot.blocked_reason` | 被拦截锁定原因 | `"BUDGET_UNCONFIRMED_OR_ZERO" \| "ZERO_MARGINAL_RETURN" \| null` | 非空则渲染锁定卡 |
| `q4_pivot.approved_budget_cap` | 已确认可用额度上限 | `float >= 0` | |
| `q4_pivot.primary_scenario` | 主展示情景（默认 `mid`） | `"lo" \| "mid" \| "hi"` | |
| `q4_pivot.projections_by_scenario[k]` | 各情景预测（GMV / 费比） | `{ gmv_p10, gmv_p50, gmv_p90, fee_ratio_p50, gmv_deterministic, fee_ratio_deterministic }` | L0 仅用 `*_deterministic` |
| `q4_pivot.target_gmv_progress_mid` | 基准情景 GMV 目标达成率 | `float \| null` | |
| `q4_pivot.daily_allocation_plan[]` | 剩余日度大促倾斜花费计划 | `{ date, psi, spend }` | 无未来逐日费比 |

### A.6 `RawCanonicalTable.rows[]`（历史日度原始表，渲染时必须 `date <= τ`）

`date` · `gmv_local` · `gr_local` · `refund_local` · `spend_ad` · `spend_other_ad` · `ad_gr_ad` · `attr_share` · `is_promo` (`0 | 1`)

### A.7 `DecisionSnapshot.audit_trace` & `BacktestReport`（仅限 EvidenceDrawer 展示）

- **`audit_trace`**：`spec_version` · `bootstrap_seed` · `bootstrap_B` · `block_length_L` · `wls_half_life_days` · `mbb_weighting` · `mbb_residual_mean_after_centering` · `mbb_n_eff` · `mbb_n_eff_np` · `mbb_dof_scale` · `mbb_hist_level_length` · `non_promo_days_used` · `promo_days_used` · `promo_multiplier_used` · `promo_multiplier_source` · `wls_slope_raw` · `wls_slope_clipped` · `slope_max_cap` · `scenario_multipliers`
- **`BacktestReport`**：`store_id` · `year` · `month` · `display_currency` · `is_anonymized_demo` · `origins` · `l0_trigger_origins` · `evaluated_non_l0_origins` · `origin_results[]`（`tau_day`、`decision_date`、`capability_tier`、`is_l0_trigger`、`l0_reason`、`actual_rem_spend_series`、`actual_fee_ratio`、`b0/b1/proposed_pred_fee_ratio`、`b0/b1/proposed_abs_error_pp`）· `summary`（`baseline0 / baseline1 / proposed` 的 `n_origins`、`mae_pp`、`rmse_pp`）

---

## 待办扩展需求（Backlog）

### B1. 可选「自定义财务结算汇率」覆盖项（已记录，待选定交互方案后实施）
- **业务诉求**：默认继续沿用平台自适应校准汇率（`ROBUST_MEDIAN_NATIVE`）；允许运营/财务按需输入固定财务结算汇率覆盖自动汇率，以对齐财务月结口径。
- **候选极简摆位方案（不增加 Row 2 拥挤度）**：
  1. **策略一（推荐）**：上移至顶栏 Row 1 成为轻量可点击「汇率状态芯片」（`汇率 · 自动 26,360` / `汇率 · 财务 25,800`），同币种店铺自动隐藏，点击就地弹迷你 Popover 切换。
  2. **策略二**：合并进 Row 2 现有「预算」胶囊，升级为「预算与口径」双段 Popover，同时收口原 `showFallbackFx` 异常提示框。
  3. **策略三**：顶栏零改动，挂在 Card 4（双口径桥接）底部辅标区 + `UploadModal` 建店可选栏。
- **后端契约注意点**：现有 `StorePolicyConfig.fallback_fx_rate`（`src/engine/fx_calibrator.py`）仅在自动校准失败时兜底生效；实施本需求时需新增独立可选字段（如 `override_fx_rate`），置空走原链路、填正数则在 `/evaluate` 与 `/month-end-summary` 中全局覆盖，并在 `fx_calibration.method` 中显式标记，零破坏现有黑盒测试。

---

## 变更记录

| 版本 | 日期 | 变更说明 | 状态 |
|---|---|---|---|
| v0.1 | 2026-12-28 | 初版待用户填写稿：锁定单视图 5 卡 Bento 骨架、预览版上传弹窗与 SSOT 红线；保留预算输入口方案、5 卡图表选型及阶段二字段绑定表待用户填写 | 待拍板 |
| v0.1.1 | 2026-12-28 | 锁定 Card 1（Hero 主视觉卡）：左段真实每日广告花费脉冲 + 累计费比单调三次贝塞尔平滑曲线（无过冲），右段直线虚引月末区间锚点（自动兼容 L1/L2 概率区间与 L0 确定性，不设手动切换）及 3px 黑底悬浮焦点卡 | 进行中 |
| v0.1.2 | 2026-12-28 | 锁定 Card 4（Q1 双口径桥接卡）：3 阶无损 F9 横档瀑布图（平台反推 → 口径综合偏差 κ → 公司考核费比）+ 底部补贴因子/归因占比/成对覆盖天数辅标 | 进行中 |
| v0.2 | 2026-12-28 | 完成全部 5 张核心 Bento 卡片锁定：细化 Card 1 情景 Tab 白话文案，锁定 Card 2（3 页轮播 + 第 1 页方案 A 三档达标概率柱图与白话约束）、Card 3（极简 3 行交互表 + 底部 2 行详情条与白话摩擦标签）及 Card 5（L3 大促倾斜日度棒棒糖图 + 3 档情景摘要表） | 进行中 |
| **v1.0** | **2026-12-28** | **正式冻结版**：锁定双行极简顶栏（放大加粗标题、`6%–30%` 滑块、预算双口弹窗、人话能力徽章、浏览器本地多店下拉切换、保留「导出快照」）、锁定 `UploadModal` 增量规则与 `EvidenceDrawer`、补齐第 6 章逐卡 SSOT 字段绑定总表与第 7 章 12 条 QA 验收清单 | **已冻结** |
| **v1.0.1** | **2026-12-28** | 细化 Card 1 等距日历轴与极端日期防碰撞规则：横轴改为全月 `1..M` 严格等距（右侧固定标签带），3px 黑底白卡固定右上角（方案 A），目标胶囊钉在左 Y 轴刻度位，幽灵锚点/提示语/日期刻度按剩余宽度自适应 | **已冻结** |
| **v1.0.2** | **2026-12-29** | 精修 Card 1 紧凑度与右轴对齐：移除冗余顶部说明带（改靠灰区与悬停气泡传达）、去除外置右侧缩进标签栏使图右轴与上方 `偏广告拉动`/重放按钮像素级齐平、浮卡改为紧贴图顶轻阴影浮层并钳位右界 | **已冻结** |
| **v1.1** | **2026-12-29** | 新增第 8 边界态「月末已结案复盘态（`H = 0`）」：新增只读接口 `POST /month-end-summary`（复用 Layer 1 核算原语，零改动冻结求解器与黑盒测试），支持日期下拉选月末最后一天并完整适配顶栏与 5 卡结案展示 | **已冻结** |
| **v1.2** | **2026-12-29** | 新增第 5.4 节「全 5 卡图表动效规格」（对齐 `lieflat-charts` 节奏）：锁定 Card 1 三段式叙事（每日花费脉冲 `~15ms/天` 波浪长高 + 累计费比曲线 `0.5s` 从 1 日逐日描至 `τ` + 端点弹出 + 右侧虚引与锚点展开），全 5 卡统一接通 `triggerKey` 自动重播与顶栏 `replayTick` 全局重放 | **已冻结** |
