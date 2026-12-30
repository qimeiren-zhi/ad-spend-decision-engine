<div align="right">
  <b>English</b> | <a href="README.zh-CN.md">简体中文</a>
</div>

# Fee-Ratio Decision Engine

**Turn mid-month TikTok Shop ad pacing from gut-feel guesswork into probability-backed strategy.**

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Open%20App-C2FF47?labelColor=18181B)](https://ad-spend-decision-engine.vercel.app/)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](src/api/main.py)
[![React 18](https://img.shields.io/badge/React-18%20%2B%20TypeScript-61DAFB?logo=react&logoColor=black)](web/package.json)
[![Bilingual UI](https://img.shields.io/badge/UI-English%20%7C%20%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-222222)](web/src/locales/)

> **Live Demo:** **[https://ad-spend-decision-engine.vercel.app/](https://ad-spend-decision-engine.vercel.app/)** *(interactive cockpit with anonymized demo data — no login required)*

**Fee-Ratio Decision Engine** helps cross-border e-commerce teams reconcile daily **TikTok Shop ad ROI** with month-end **company fee-ratio KPIs**. At any day of the month, it estimates whether a store can still hit its fee-ratio target, compares concrete spend paths (**Pause / Throttle / Scale**), and shows when to pivot remaining budget into **GMV growth** for the next month.

![Fee-Ratio Decision Engine — English Cockpit Overview](docs/assets/readme/01-cockpit-overview-en.png)

> *Demo snapshot (`Store_Alpha_SEA`, Dec 20, 11 days left): The ad dashboard shows `9.46×` ROI (implying `10.57%` cost), but actual company fee ratio has already reached `11.47%` against a `10.00%` target. The engine classifies the month as **Savable** and recommends throttling remaining spend to `$605` (`≤ $655` safe cap, ~$55/day) to land at a `9.70%` median fee ratio.*

---

## Contents

- [1. The Problem & Who It's For](#1-the-problem--who-its-for)
- [2. Product Walkthrough](#2-product-walkthrough)
- [3. How It Works & Known Limits](#3-how-it-works--known-limits)
- [4. Quick Start & Deployment](#4-quick-start--deployment)
- [5. Project Layout & Docs](#5-project-layout--docs)

---

## 1. The Problem & Who It's For

### Two Metrics That Never Line Up

On **TikTok Shop** (especially with automated `GMV Max` campaigns), ad operators and finance teams end up looking at two different yardsticks:

- **What operators watch every day:** Platform algorithmic ROI (`Ad-Attributed Gross Revenue ÷ Ad Spend`). The platform's attribution rules are largely a black box — it bundles organic orders that occur during active campaigns, includes platform price subsidies, and converts currencies using an unpublished internal FX rate.
- **How the company scores performance at month-end:** Traditional financial **Fee Ratio** (`Total Ad Spend ÷ Total Store Net GMV`), excluding platform subsidies and anchored to actual store-level sales.

Because these two figures use different scopes and currencies, **`1 / Platform ROI ≠ Company Fee Ratio`**. Managing a company fee-ratio KPI by eyeballing platform ROI routinely backfires — and the gap gets even wider during mega-sales or aggressive scaling, when heavier ad spend claims a larger share of organic orders.

### Mid-Month Guesswork Costs Real Money

The sharpest pain hits around Days 15–22 of the month, right after heavy campaign spending pushes actual fee ratio over target. Without an objective forecast, operators and supervisors are forced to gamble on instinct:

- *If we keep spending at this pace, how far off target will we end up?*
- *We are already way over — if we pause ads completely tomorrow, can organic orders even bring it back?*
- *If pausing hurts store momentum or isn't enough, how much should we cut, or can we scale at a higher ROI to dilute earlier spend?*
- *If hitting target is mathematically out of reach, why keep starving traffic instead of putting remaining budget into GMV growth to build momentum for next month?*

Relying on gut feel creates expensive decision friction: burning budget chasing an unreachable target, panicking and pausing too early, or debating budget approvals without shared numbers. **This tool turns mid-month fee control from a gamble into a quantified, probability-backed comparison of concrete strategies.**

### Who It's Built For

- **Ad Operators:** Check real company fee-ratio progress in a minute, know whether the month is savable, and get actionable remaining spend caps instead of facing a month-end surprise.
- **Managers & E-Commerce Companies:** Review budget overrides or approve a pivot to GMV growth using the same objective forecast as the operator, cutting down guesswork and management friction.

```mermaid
flowchart LR
    Q1["1. Reality Check
    Reconcile Platform ROI
    vs. True Company Fee Ratio"] --> Q2{"2. Rescue Check
    Can this month still
    hit target?"}
    Q2 -->|"On Track / Savable / Borderline"| Q3["3. Action Plan
    Compare Pause, Throttle & Scale
    with budget & ROI guardrails"]
    Q2 -->|"Off Track"| Q4["4. GMV Pivot
    Allocate remaining budget across
    peak & promo days for next month"]
```

---

## 2. Product Walkthrough

### Five-Card Decision Cockpit

Everything fits on one screen with a one-click **`EN / 中文`** toggle, and every card reads from a single backend calculation snapshot so numbers stay consistent across the entire view:

- **Monthly Statement (Top-Left):** Plots realized daily ad spend (marking promo peaks), cumulative company fee ratio through the decision date, and a month-end projection band without inventing fake day-by-day future curves.
- **Insight Card (Top-Right):** Summarizes the recommended move in plain language and shows target-hit probabilities across three traffic assumptions (**Organic-Led**, **Base**, **Ad-Driven**) against a `70%` confidence bar.
- **Action Comparison (Bottom-Left):** Compares **Pause**, **Throttle**, and **Scale** side by side. Clicking a row updates the focus callouts across the top cards immediately.
- **Dual-Caliber Bridge (Bottom-Center):** Reconciles platform-implied cost (`1 / ROI`) to actual company fee ratio step by step, breaking out the opposing pull of **platform subsidies** (pushing fee ratio up) and **organic/non-attributed orders** (pulling fee ratio down).
- **GMV Growth Pivot (Bottom-Right):** Activates once a remaining budget cap is set, showing how to pace spend across upcoming days if you choose to prioritize GMV volume.

### Dynamic Pacing: Pause, Throttle, or Scale

Adjusting the **Decision Date**, **Target Fee Ratio (`6%–30%`)**, or **Remaining Budget** recomputes all five cards in under `100ms`. Within any feasible range, the engine selects the **GMV-maximizing safe spend (`Max85`)** — letting you deploy as much budget as safely maintains high target-hit confidence rather than defaulting to an overly timid midpoint. Practical friction warnings (cold-start risk after pausing >5 days, pacing risk from >20% ROI jumps, or budget approval thresholds) appear right alongside the numbers, and required platform ROI is shown only when scaling is feasible.

![Dynamic Target & Budget Switching — Scale Feasible View](docs/assets/readme/03-dynamic-scale-on-track-en.png)

> *Raising the target to `13.0%` with a `USD 2,500` remaining budget flips the status to **On Track**, unlocks **Scale** (`$1,715` recommended spend, `$156/day`), and surfaces the exact **`Req. Platform ROI 6.71×`** guardrail.*

### Pivoting to GMV Growth

When rescuing the current month's fee ratio is no longer realistic — or when you want to test an offensive push — entering a confirmed remaining budget unlocks a day-by-day budget schedule weighted toward high-conversion weekdays and promo days, along with projected month-end GMV attainment across all three scenarios.

![Q4 GMV Growth Pivot & Daily Pacing Allocation](docs/assets/readme/02-gmv-growth-pivot-en.png)

### Multi-Market Data Upload

Upload raw daily `.xlsx` or `.csv` exports for any local/ad currency pair (`VND/USD`, `THB/USD`, `IDR/USD`, `USD/USD`, etc.), attach built-in promo calendars (**VN / TH / ID / US**) or a custom promo CSV, and switch between multiple stores saved locally in your browser. Formula-heavy summary tabs are automatically caught on upload so broken Excel sheets don't corrupt calculations, and any state can be exported as a JSON snapshot.

---

## 3. How It Works & Known Limits

### Core Calculation Approach

1. **Caliber & FX Alignment:** Reconciles ad spend and store sales into a unified currency. When store sales and ad spend settle in different currencies, implied platform FX is self-calibrated from high-confidence paired days via a robust median (falling back to prior-month or manual spot rates when needed).
2. **Adaptive Routing by Data Depth (`L0 / L1 / L2`):**
   - **`Full Model · L2`** (≥3 full months & ≥6 promo days): Applies weekday patterns, spend-controlled promo lift, and recency-weighted trend estimation.
   - **`Recent · L1`** (≥7 non-promo days with spend variation): Uses recency-weighted trends and probability bands without overfitting weekday seasonality.
   - **`Manual · L0`** (new store, sparse days, or flat/non-positive ad response): Switches cleanly to deterministic accounting with manual baseline/lift sliders — never fabricating probabilities when data cannot support them.
3. **Uncertainty & Elasticity Bands:** Preserves day-to-day residual correlation via decay-weighted block resampling (`2,000` draws) and brackets unobservable causal ad elasticity across three transparent scenarios (`Organic-Led`, `Base`, `Ad-Driven`). Full formulas are documented in [`docs/math_spec_v1_7.md`](docs/math_spec_v1_7.md).

### Rolling-Origin Backtest

Clicking **`Evidence`** opens the backtest and audit drawer. Evaluated strictly on past data (`t ≤ τ`) with identical actual remaining spend fed to every model across six December checkpoints (`D7–D25`), the engine cuts month-end fee-ratio forecast error by ~80% compared to naive pacing rules:

![Evidence, Backtest & Technical Audit Drawer](docs/assets/readme/04-evidence-backtest-audit-en.png)

| Model | Checkpoints (`2025-12`) | MAE (pp) | RMSE (pp) |
| :--- | :---: | :---: | :---: |
| `Baseline 0` *(Naive MTD Pace)* | 6 (`D7–D25`) | `2.08 pp` | `2.17 pp` |
| `Baseline 1` *(Simple Daily Mean)* | 6 (`D7–D25`) | `2.39 pp` | `2.54 pp` |
| **`Proposed Engine (v1.7)`** | **6 (`D7–D25`)** | **`0.41 pp`** | **`0.52 pp`** |

### Scope & Limitations

- **Single-store backtest sample:** Although the engine is currency- and scale-agnostic, the backtest figures above come from one anonymized Southeast Asian store (164 days). Accuracy on other categories or markets will depend on organic stability and campaign intensity.
- **Observational spend bias:** Historical ad spend naturally rises on high-demand days rather than coming from randomized A/B tests, which is why actions are evaluated across three elasticity scenarios instead of claiming exact causal ROI.
- **Decision reference:** Built to guide mid-month pacing and budget decisions; final performance settlement follows corporate finance accounting.

---

## 4. Quick Start & Deployment

**Requirements:** Python `>= 3.11`, Node.js `>= 18`.

### 1. Run the Backend & Tests

```bash
git clone https://github.com/qimeiren-zhi/ad-spend-decision-engine.git
cd ad-spend-decision-engine

python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -e ".[dev]"
pytest
uvicorn src.api.main:app --reload --host 127.0.0.1 --port 8000
```

OpenAPI docs are available at `http://127.0.0.1:8000/docs`.

### 2. Run the Frontend

```bash
cd web
npm install
npm run dev
```

Open the local URL shown by Vite (usually `http://127.0.0.1:5173` or `5174`). Click **`中文 / EN`** in the top-right corner to switch languages.

### 3. Cloud Deployment (Railway + Vercel)

- **Live Demo:** [https://ad-spend-decision-engine.vercel.app/](https://ad-spend-decision-engine.vercel.app/)
- **Backend (Railway):** Deploy from the repository root using [`Dockerfile`](Dockerfile), and set `CORS_ORIGINS` to your Vercel domain.
- **Frontend (Vercel):** Deploy the `web/` directory (`web/vercel.json`) and set `VITE_API_BASE_URL` to your Railway backend URL (see [`web/.env.example`](web/.env.example)). Built-in offline snapshots keep the demo usable even while the backend warms up.

---

## 5. Project Layout & Docs

```text
ad-spend-decision-engine/
├── src/
│   ├── adapters/            # Excel/CSV ingestion & anonymizer
│   ├── engine/              # Core accounting, FX, routing & solver
│   ├── evaluation/          # Baselines & rolling backtest
│   ├── schemas/             # Pydantic data contracts
│   └── api/                 # FastAPI endpoints
├── web/                     # React + TypeScript Bento UI
├── data/
│   ├── demo_anonymized/     # Anonymized demo store & offline snapshots
│   └── promo_presets/       # Promo calendars (VN, TH, ID, US)
├── tests/                   # Invariant, leakage & unit tests
├── docs/                    # Specifications & README screenshots
├── Dockerfile               # Backend container (Railway)
├── README.md                # English docs
└── README.zh-CN.md          # Chinese docs
```

**Technical Documentation:**
[Math Spec (`v1.7`)](docs/math_spec_v1_7.md) · [Architecture](docs/architecture.md) · [Data Contract](docs/data_contract.md) · [EDA & Identifiability Audit](docs/eda_identifiability_audit.md) · [Frontend Spec](docs/FRONTEND_SPEC.md)

**Demo Data Privacy:** The bundled dataset (`Store_Alpha_SEA`) is anonymized by scaling all monetary fields by a uniform positive constant, keeping every ratio, probability, and percentage-point error identical while masking real revenue figures.
