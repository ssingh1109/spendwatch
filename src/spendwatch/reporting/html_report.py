"""Styled Jinja2 HTML executive monthly brief exporter."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape

from spendwatch.domain.models import LeakFinding


class HTMLReportExporter:
    """Renders an executive-ready HTML monthly money brief."""

    def __init__(self, template_dir: Path | None = None) -> None:
        default_dir = Path(__file__).parent / "templates"
        self.env = Environment(
            loader=FileSystemLoader(str(template_dir or default_dir)),
            autoescape=select_autoescape(["html", "j2"]),
        )

    def export(
        self,
        output_path: Path,
        period: str,
        kpi_context: dict[str, object],
        bullets: list[str],
        brief_source: str,
        leaks: list[LeakFinding],
        category_df: pd.DataFrame,
        subscription_df: pd.DataFrame,
    ) -> Path:
        template = self.env.get_template("monthly_brief.html.j2")
        categories = [
            {
                "category": str(r["category"]),
                "net_spend": float(r["net_spend"]),
                "monthly_budget": float(r["monthly_budget"]),
                "budget_variance": float(r["budget_variance"]),
                "mom_delta": float(r["mom_delta"]) if pd.notna(r["mom_delta"]) else None,
            }
            for _, r in category_df.sort_values("net_spend", ascending=False).iterrows()
        ]
        subs = [
            {
                "merchant": str(r["merchant"]),
                "account_name": str(r["account_name"]),
                "previous_amount": float(r["previous_amount"]) if pd.notna(r["previous_amount"]) else None,
                "billing_amount": float(r["billing_amount"]),
                "price_change_pct": float(r["price_change_pct"]) if pd.notna(r["price_change_pct"]) else None,
                "effective_from": str(r["effective_from"]),
                "is_current": bool(r["is_current"]),
            }
            for _, r in subscription_df.iterrows()
        ]
        html = template.render(
            period=period,
            sym=kpi_context.get("currency_symbol", "₹"),
            kpi=kpi_context,
            bullets=bullets,
            brief_source=brief_source,
            leaks=leaks,
            categories=categories,
            subscriptions=subs,
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(html, encoding="utf-8")
        return output_path
