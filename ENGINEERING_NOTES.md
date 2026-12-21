# Engineering Notes & AI-Assisted Development Log

Documenting key architecture tradeoffs and concrete quality checks reviewed during development.

## Architecture Decisions
1. **Repository Pattern (`SQLite` + `SQL Server`)**:
   - Reviewers rarely want to spin up Docker SQL Server just to evaluate a portfolio repo. Keeping identical `WarehouseRepository` contracts lets anyone run the full pipeline locally via SQLite in seconds while exposing real T-SQL DDL, window-function views, and SCD Type 2 stored procedures in `sql/tsql/`.
2. **Rule Specificity & Refund Inheritance**:
   - Ordering regex rules most-specific-first ensures `Swiggy Instamart` maps to `Groceries` (essential) rather than `Food Delivery` (discretionary).
   - Refund/reversal rows inherit the original debit's category so netting happens accurately inside the exact category that incurred the charge.
3. **Grounded AI Brief Invariant**:
   - Allowing an LLM to run free-form math or unvalidated SQL causes subtle numeric hallucinations. Instead, `build_kpi_context()` emits a compact, verified metric JSON, and the LLM strictly summarizes pre-computed values (with deterministic offline fallback).

## AI-Assisted Workflow & Quality Checks
- Accelerated boilerplate scaffolding (HTML Jinja2 template, T-SQL view templates, test fixtures) using AI assistance.
- Manually audited high-risk financial invariants:
  - Verified `signed_amount` netting for refunds vs. transfers so credit-card bill settlements never inflate spending totals.
  - Added an **idempotency test** (`IngestionPipeline.run()` executed twice) confirming row counts remain invariant.
  - Scoped recurring subscription detection against volatile utility bills (`len(versions) <= 3`) to avoid false-positive price-hike alerts on electricity bills.
