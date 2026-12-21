"""Multi-tab formatted Excel workbook exporter using OpenPyXL."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from spendwatch.domain.models import LeakFinding


class ExcelReportExporter:
    """Exports an executive multi-tab SpendWatch Excel pack."""

    _HEADER_FILL = PatternFill(start_color="1D4ED8", end_color="1D4ED8", fill_type="solid")
    _HEADER_FONT = Font(color="FFFFFF", bold=True, size=11)
    _TITLE_FONT = Font(color="162033", bold=True, size=14)

    def export(
        self,
        output_path: Path,
        period: str,
        bullets: list[str],
        cashflow_df: pd.DataFrame,
        variance_df: pd.DataFrame,
        leaks: list[LeakFinding],
        subscription_df: pd.DataFrame,
    ) -> Path:
        wb = Workbook()

        # Tab 1: Executive Summary
        ws = wb.active
        ws.title = "Executive Summary"
        ws["A1"] = f"SpendWatch Executive Pack — {period}"
        ws["A1"].font = self._TITLE_FONT
        ws["A3"] = "Key Takeaways"
        ws["A3"].font = Font(bold=True, size=12)
        for idx, bullet in enumerate(bullets, start=4):
            ws.cell(row=idx, column=1, value=f"• {bullet}").alignment = Alignment(wrap_text=True)
        ws.column_dimensions["A"].width = 110

        # Tab 2: Monthly Cash Flow
        self._write_df_sheet(wb, "Monthly Cash Flow", cashflow_df)

        # Tab 3: Silent Spend Leaks
        leak_rows = [
            {
                "Severity": lk.severity.upper(),
                "Type": lk.leak_type,
                "Finding": lk.title,
                "Category/Merchant": lk.merchant_or_category,
                "Monthly Impact": lk.monthly_impact,
                "Annualized Impact": lk.annualized_impact,
                "Detail": lk.detail,
            }
            for lk in leaks
        ]
        self._write_df_sheet(wb, "Silent Leaks", pd.DataFrame(leak_rows))

        # Tab 4: Category Variance
        self._write_df_sheet(wb, "Category Variance", variance_df)

        # Tab 5: Subscriptions (SCD2)
        self._write_df_sheet(wb, "Subscriptions SCD2", subscription_df)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        wb.save(output_path)
        return output_path

    def _write_df_sheet(self, wb: Workbook, title: str, df: pd.DataFrame) -> None:
        ws = wb.create_sheet(title=title)
        if df.empty:
            ws.cell(row=1, column=1, value="No data available")
            return
        for col_idx, col_name in enumerate(df.columns, start=1):
            cell = ws.cell(row=1, column=col_idx, value=str(col_name))
            cell.fill = self._HEADER_FILL
            cell.font = self._HEADER_FONT
            cell.alignment = Alignment(horizontal="center")

        for row_idx, row in enumerate(df.itertuples(index=False, name=None), start=2):
            for col_idx, val in enumerate(row, start=1):
                if pd.isna(val):
                    ws.cell(row=row_idx, column=col_idx, value=None)
                elif isinstance(val, (int, float)):
                    cell = ws.cell(row=row_idx, column=col_idx, value=val)
                    cell.number_format = "#,##0.00" if isinstance(val, float) else "#,##0"
                else:
                    ws.cell(row=row_idx, column=col_idx, value=str(val))

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(df.columns))}{len(df) + 1}"
        for col_idx, col_name in enumerate(df.columns, start=1):
            sample = [len(str(col_name))] + [len(str(v)) for v in df[col_name].head(30).tolist()]
            ws.column_dimensions[get_column_letter(col_idx)].width = min(max(sample) + 4, 48)
