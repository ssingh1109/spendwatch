# SpendWatch — Implementation Plan
**Personal Cash-Flow & Silent Spend-Leak Auditor**

Built to showcase production-grade Python analytics engineering aligned with the **D. E. Shaw Global Analytics and Reporting (GAR)** role requirements.

---

## 1. Problem Statement
Everyday individuals have transactions scattered across multiple bank accounts, credit cards, and UPI/wallet apps with messy merchant descriptions (`POS*SWIGGY-BLR-88219`), internal self-transfers that double-count spending, failed-payment reversals/refunds, forgotten recurring subscriptions, and silent price hikes. SpendWatch turns raw multi-account exports into an auditable analytical warehouse, surfaces “silent spend leaks,” answers *why* monthly spend changed, and generates an executive-grade monthly brief.

## 2. JD Technology Mapping
| JD Requirement | SpendWatch Implementation |
| :--- | :--- |
| **Python OOP & Modular Design** | Abstract base classes (`BaseStatementParser`, `WarehouseRepository`, `MetricCalculator`), Pydantic config/models, type hints, structured logging |
| **Reusable Internal Library** | Installable `src`-layout package (`pyproject.toml`) imported by CLI, reporting pipeline, tests, and dashboard |
| **SQL & Data Warehousing** | Star schema (`fact_transactions`, `dim_account`, `dim_merchant`, `dim_category`, `dim_date`, `dim_subscription` with **SCD Type 2** price history) |
| **Microsoft SQL Server (T-SQL)** | Complete T-SQL DDL, analytical CTE/window-function views, stored procedures, `docker-compose.yml`, and SQLAlchemy/`pyodbc` repository implementation (plus zero-setup SQLite adapter) |
| **Panel Interactive Dashboard** | Multi-page HoloViz **Panel** app with KPI cards, cash-flow waterfall, silent-leak audit table, variance drill-down, and what-if savings simulator |
| **Automated Reporting Pipelines** | Scheduled CLI exporting a styled **HTML Executive Brief** (Jinja2) and multi-tab **Excel pack** (`openpyxl`) |
| **AI-Based Tools & AI-Assisted Dev** | Grounded narrative brief generator reading *only* pre-computed KPI JSON (optional LLM API + deterministic fallback) + `ENGINEERING_NOTES.md` |
| **GitHub Workflows & Code Quality** | `pytest` suite covering real financial edge cases, `ruff` lint/format config, GitHub Actions CI |

## 3. Architecture & Folder Structure
```text
spendwatch/
├── PLAN.md
├── README.md
├── ENGINEERING_NOTES.md
├── pyproject.toml
├── docker-compose.yml
├── .github/workflows/ci.yml
├── config/
│   ├── rules.yml               # Merchant normalization & categorization rules
│   └── budgets.yml             # Monthly budgets & alert thresholds
├── sql/
│   ├── tsql/                   # SQL Server star schema, views, stored procedures
│   └── sqlite/                 # Zero-setup local SQLite equivalent
├── src/spendwatch/
│   ├── config.py
│   ├── logging_config.py
│   ├── domain/models.py        # Typed domain records
│   ├── data/                   # Synthetic generator, parsers, normalizer, ETL
│   ├── warehouse/              # Repository pattern (SQLite + SQL Server) & SCD Type 2
│   ├── analytics/              # KPI engine, waterfall, leak detectors, DQ checks, simulator
│   ├── reporting/              # Grounded AI brief, HTML (Jinja2), Excel (openpyxl)
│   ├── app/dashboard.py        # Multi-page HoloViz Panel executive dashboard
│   └── cli.py                  # Unified CLI entry point
└── tests/                      # Unit & integration tests
```

## 4. Phased Delivery Plan
1. **Scaffold & Config** — `pyproject.toml`, Pydantic config, YAML rules/budgets, Docker SQL Server setup.
2. **Data Layer** — Seeded synthetic generator (12+ months across salary bank, secondary bank, credit card, UPI with realistic edge cases: self-transfers, refunds, failed UPI reversals, duplicate debits, subscription price hikes, late-night dining creep), pluggable OOP parsers, merchant normalizer, transfer/refund matcher.
3. **Warehouse Layer** — T-SQL star schema + analytical views + stored procedures; SQLite mirror; Repository abstraction; SCD Type 2 tracking for subscription prices.
4. **Analytics & Leak Detection** — Data-quality validator, KPI/cash-flow waterfall/MoM variance decomposition, recurring subscription & price-hike detector, duplicate-charge detector, late-night/weekend impulse analyzer, what-if savings simulator.
5. **Automated Reporting & Grounded AI Brief** — Deterministic + optional LLM narrative generator grounded strictly in computed metrics, styled Jinja2 HTML report, formatted multi-tab Excel workbook.
6. **Panel Dashboard** — Executive Overview, Silent Spend Leaks, Variance & Drivers, What-If Simulator, Data Quality tabs.
7. **Verification & Docs** — Comprehensive `pytest` suite, `ruff` compliance, GitHub Actions CI, `README.md` with architecture diagram and discovered insights, `ENGINEERING_NOTES.md`.

## 5. Key Financial Edge Cases Explicitly Handled
- **Internal Self-Transfers:** Bank → Credit Card bill payment and Bank A → Bank B transfers are paired and excluded from income/expense totals to prevent double-counting.
- **Refunds & Failed UPI Reversals:** Matched within a configurable day window by normalized merchant + amount and netted cleanly.
- **Duplicate Debits:** Same merchant + amount + account within 48 hours flagged as potential accidental double charge.
- **Subscription Price Hikes (SCD Type 2):** Tracks historical price versions (`effective_from`, `effective_to`, `is_current`) so a ₹499 → ₹649 jump is surfaced with exact annualized impact.
- **Messy Merchant Strings:** Regex/rule normalization collapses strings like `POS*SWIGGY-HYD-9281` and `UPI/Swiggy Instamart/41029` to canonical merchants.
- **Late-Night & Weekend Impulse Creep:** Flags discretionary spend occurring after 21:00 or on weekends against historical baseline.

## 6. Success Criteria
- `spendwatch generate && spendwatch ingest && spendwatch report` runs end-to-end cleanly with zero manual edits.
- All `pytest` unit & integration tests pass.
- Panel dashboard serves interactively with cross-filtering across accounts/months/categories.
- Generated HTML & Excel reports clearly quantify spend leaks and explain MoM cash-flow variance.
