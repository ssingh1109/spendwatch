<div align="center">

# SpendWatch
### Personal Cash-Flow & Silent Spend-Leak Auditor

**Turn messy multi-account bank, credit card, and UPI statements into an auditable analytical warehouse that exposes silent spend leaks, explains *why* cash flow moved, and ships executive-ready monthly briefs.**

[![CI](https://github.com/ssingh1109/spendwatch/actions/workflows/ci.yml/badge.svg)](https://github.com/ssingh1109/spendwatch/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![HoloViz Panel](https://img.shields.io/badge/Dashboard-HoloViz%20Panel-1D4ED8)](https://panel.holoviz.org/)
[![SQL Server T-SQL](https://img.shields.io/badge/Warehouse-SQL%20Server%20%28T--SQL%29-CC2927?logo=microsoftsqlserver&logoColor=white)](sql/tsql/)
[![Code style: Ruff](https://img.shields.io/badge/lint-ruff-000000)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-0F766E.svg)](LICENSE)

</div>

---

## Executive Preview

![SpendWatch Executive Cash-Flow Overview](docs/assets/cashflow_overview.png)

![Cash-Flow Waterfall 2026-12](docs/assets/waterfall_2026_12.png)

![Late-Night Spend Creep and SCD Type 2 Price Hikes](docs/assets/silent_leaks_and_late_night.png)

> *All charts above are reproducibly generated from the project's synthetic 2026 warehouse via `python scripts/generate_assets.py`.*

---

## Sample Insights Caught (2026 Synthetic Multi-Account Ledger)

Across **656 raw transactions** from 4 heterogeneous accounts (HDFC Salary, ICICI Savings, Rewards Credit Card, Primary UPI):

| Signal Detected | Finding | Impact |
| :--- | :--- | :--- |
| **Data Hygiene** | Paired & excluded **48 internal self-transfers** (CC bills + bank transfers), matched **4 refunds/reversals** | Prevents double-counted income & spend |
| **Duplicate Debit** | Flagged **2 identical charges** within 48 hours (`Swiggy`, `Starbucks`) | Immediate recovery check |
| **SCD Type 2 Price Hikes** | **Cloud Storage** ₹219 → ₹299 (+36.5%), **Netflix** ₹499 → ₹649 (+30.1%), **Spotify** ₹119 → ₹139 (+16.8%) | **+₹3,000/yr** silent drift |
| **Overlapping Subs** | Concurrent Video Streaming (`Netflix`, `Prime`, `Hotstar`) & Audio (`Spotify`, `YouTube Premium`) | Consolidation savings flagged |
| **Q4 Late-Night Creep** | Discretionary orders after **21:00** jumped sharply in Oct–Dec vs. Q1–Q3 baseline | Highlighted in leak audit & dashboard |
| **Dec 2026 Cash Flow** | **₹70,583** net spend vs. **₹122,977** income (**42.6%** savings rate, **₹52,394** surplus pre-SIP) | −₹7,172 MoM vs. Nov (led by Shopping −₹11,201) |

---

## Architecture

```mermaid
flowchart LR
    A["Multi-Account CSVs<br/>(HDFC, ICICI, Card, UPI)"] --> B["OOP Parsers<br/>(BaseStatementParser + Factory)"]
    B --> C["MerchantNormalizer<br/>(Transfers, Refunds, Duplicates)"]
    C --> D["DataQualityValidator"]
    D --> E["WarehouseRepository<br/>(SQL Server T-SQL / SQLite)"]
    E --> F["Analytics & Leak Engine<br/>(KPIs, Waterfall, SCD2, Simulator)"]
    F --> G["Panel Dashboard<br/>(5 Interactive Tabs)"]
    F --> H["Automated Reporting<br/>(HTML Brief + Excel Pack + AI Summary)"]
```

---

## Engineering Highlights

* **Clean OOP & Installable Package (`src`-layout):** Abstract base classes (`BaseStatementParser`, `WarehouseRepository`, `MetricCalculator`), Pydantic config/domain models, strict type hints, and structured logging—imported identically by the CLI, dashboard, reporting pipeline, and tests.
* **Star-Schema Data Warehouse + SCD Type 2:** Full **Microsoft SQL Server (T-SQL)** schema ([`sql/tsql/01_schema.sql`](sql/tsql/01_schema.sql)), analytical CTE/window-function views ([`02_views.sql`](sql/tsql/02_views.sql)), and SCD Type 2 upsert stored procedure ([`03_procedures.sql`](sql/tsql/03_procedures.sql)), paired with a zero-setup SQLite adapter so anyone can run locally in seconds.
* **Programmatic Interactive Dashboard (HoloViz Panel):** 5 tabs built in [`dashboard.py`](src/spendwatch/app/dashboard.py) — *Executive Overview*, *Silent Spend Leaks*, *Variance & Drivers*, *What-If Savings Simulator* (with 5-year compounding), and *Data Quality & Audit*.
* **Automated Reporting + Scheduled Artifact Pipeline:** CLI exports a styled Jinja2 **HTML Executive Brief** and a 5-tab **OpenPyXL Excel pack**. A scheduled GitHub Actions workflow ([`monthly_report.yml`](.github/workflows/monthly_report.yml)) generates and uploads downloadable report artifacts every month (or on manual dispatch).
* **Grounded AI Summary (Zero Hallucinated Math):** [`brief.py`](src/spendwatch/reporting/brief.py) feeds *only* a compact JSON packet of verified SQL/Python KPIs to the optional LLM endpoint—never raw tables—and gracefully falls back to a deterministic narrative engine offline.
* **Automated Quality Gates:** `ruff` linting, `pytest` unit & integration tests (covering parser routing, merchant specificity, transfer pairing, refund category inheritance, idempotency, SCD Type 2 versioning, and report exports), PR template, and green GitHub Actions CI.

---

## Quickstart

```bash
git clone https://github.com/ssingh1109/spendwatch.git
cd spendwatch
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 1. Generate 12 months of seeded synthetic multi-account statements
spendwatch generate --year 2026 --seed 42

# 2. Parse, normalize, validate & load into star-schema warehouse (SQLite default)
spendwatch ingest --backend sqlite

# 3. Export executive HTML brief & multi-tab Excel pack
spendwatch report --backend sqlite --no-llm

# 4. Launch interactive HoloViz Panel dashboard
spendwatch serve
```

### Optional: Microsoft SQL Server (T-SQL) Backend
```bash
export MSSQL_SA_PASSWORD="YourStrong!Password123"
docker compose up -d
pip install -e ".[sqlserver]"
export SPENDWATCH_MSSQL_URL="mssql+pyodbc://sa:${MSSQL_SA_PASSWORD}@localhost:1433/master?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes"
spendwatch ingest --backend sqlserver
```

---

## Project Layout

```text
spendwatch/
├── .github/
│   ├── pull_request_template.md
│   └── workflows/
│       ├── ci.yml                  # Lint + pytest + E2E smoke pipeline
│       └── monthly_report.yml      # Scheduled monthly HTML/Excel artifact build
├── config/                         # YAML merchant rules & monthly budgets
├── docs/assets/                    # Generated retina visual previews
├── scripts/generate_assets.py      # Reproducible chart generator from warehouse
├── sql/
│   ├── tsql/                       # SQL Server DDL, views, SCD2 stored procedure
│   └── sqlite/                     # Zero-setup local star-schema mirror
├── src/spendwatch/
│   ├── domain/                     # Typed Pydantic models
│   ├── data/                       # Generator, OOP parsers, normalizer, ETL
│   ├── warehouse/                  # Repository abstraction (SQLite + SQL Server)
│   ├── analytics/                  # KPIs, waterfall, leak detectors, DQ, simulator
│   ├── reporting/                  # Grounded AI brief, Jinja2 HTML, OpenPyXL Excel
│   ├── app/dashboard.py            # 5-tab HoloViz Panel application
│   └── cli.py                      # Unified CLI entry point
└── tests/                          # Unit & integration test suite
```

## Verification & Documentation

```bash
ruff check src tests
pytest
```

* [`PLAN.md`](PLAN.md) — full architecture plan and edge-case checklist
* [`ENGINEERING_NOTES.md`](ENGINEERING_NOTES.md) — design tradeoffs & AI-assisted development review log
* [`CONTRIBUTING.md`](CONTRIBUTING.md) — branch/PR workflow and adding new statement parsers
* [`LICENSE`](LICENSE) — MIT License
