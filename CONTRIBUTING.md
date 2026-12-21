# Contributing to SpendWatch

Thank you for checking out **SpendWatch**! This repository follows lightweight team-engineering practices:

## Workflow
1. Create a focused feature branch from `main` (e.g., `feat/icici-pdf-parser` or `fix/refund-window`).
2. Keep business logic inside `src/spendwatch/` — avoid duplicating KPI math inside UI or report templates.
3. Add or update unit tests under `tests/` for any new parser, metric, or leak rule.
4. Run quality checks before opening a Pull Request:
   ```bash
   ruff check src tests
   pytest
   ```
5. Open a PR using the included template and wait for GitHub Actions CI to turn green before merging.

## Adding a New Bank Statement Parser
1. Subclass `BaseStatementParser` in `src/spendwatch/data/parsers.py`.
2. Register the filename key in `StatementParserFactory._REGISTRY`.
3. Add unit tests covering debit rows, credit rows, and blank/malformed lines in `tests/test_parsers.py`.
