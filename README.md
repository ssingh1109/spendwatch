# SpendWatch — Personal Cash-Flow & Silent Spend-Leak Auditor

A production-style Python analytics platform that solves an everyday problem: turning messy, multi-account bank, credit card, and UPI exports into an auditable analytical warehouse that exposes **silent spend leaks** (price hikes, overlapping subscriptions, duplicate charges, late-night impulse creep, and budget breaches), explains *why* monthly spending moved, and generates executive-ready reports.

> Built with **Python OOP**, an installable `src`-layout library, **Microsoft SQL Server (T-SQL)** star schema (with SCD Type 2 history & zero-setup SQLite mirror), **HoloViz Panel**, automated HTML/Excel reporting, a **grounded AI brief generator**, and **GitHub Actions CI**.

---

## Architecture

```mermaid
flowchart LR
    A["Multi-Account CSVs<br/>(HDFC, ICICI, Card, UPI)"] --> B["OOP Parsers<br/>(BaseStatementParser + Factory)"]
    B --> C["MerchantNormalizer<br/>(Transfers, Refunds, Duplicates)"]
    C --> D["DataQualityValidator"]
    D --> E["WarehouseRepository<br/>(SQL Server T-SQL / SQLite)"]
    E --> F["Analytics & Leak Engine<br/>(KPIs, Waterfall, SCD2, Simulator)"]
    F --> G["Panel Dashboard<br/>(Interactive Executive App)"]
    F --> H["Automated Reporting<br/>(HTML Brief + Excel Pack + AI Summary)"]
```

---

## Quickstart (Zero Setup)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# 1. Generate 12 months of realistic synthetic statements (4 accounts)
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
All T-SQL DDL, CTE/window-function views, and SCD Type 2 stored procedures live in [`sql/tsql/`](sql/tsql/).

---

## Key Capabilities & Financial Edge Cases Handled

* **Self-Transfer Elimination:** Pairs outgoing bank transfers with incoming credit-card bill settlements / secondary bank credits so money moved between your own accounts is never double-counted.
* **Refund & Reversal Matching:** Matches credits/reversals to prior debits within a configurable window and nets them inside the original spending category.
* **Duplicate Debit Detection:** Flags identical merchant + account + amount charges occurring within 48 hours.
* **SCD Type 2 Subscription Price History:** Tracks historical price versions (`effective_from`, `effective_to`, `is_current`, `price_change_pct`) in `dim_subscription` to catch silent hikes like ₹499 → ₹649 (+30%).
* **Grounded AI Brief Generator:** The LLM only reads a compact JSON summary of pre-computed SQL/Python metrics—never raw tables or unverified math—and falls back cleanly to a deterministic narrative engine offline.
* **Interactive Panel Dashboard:** Executive Overview, Silent Spend Leaks, Variance & Drivers, What-If Savings Simulator (with 5-year compounding), and Data Quality Audit tabs.

---

## Running Tests & Linting

```bash
ruff check src tests
pytest
```

See [`PLAN.md`](PLAN.md) for the full design roadmap and [`ENGINEERING_NOTES.md`](ENGINEERING_NOTES.md) for architecture tradeoffs and AI-assisted development notes.
