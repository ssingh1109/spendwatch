"""Grounded AI executive brief generator.

Important design invariant: the LLM NEVER queries raw tables or performs math.
It receives only a compact, pre-computed JSON summary of verified KPIs and leak
findings. When no API key is configured, a deterministic narrative engine emits
the exact same executive bullet format so pipelines stay reproducible offline.
"""

from __future__ import annotations

import json
import os
from typing import Any

import pandas as pd

from spendwatch.domain.models import LeakFinding
from spendwatch.logging_config import get_logger

logger = get_logger(__name__)


def build_kpi_context(
    cashflow_df: pd.DataFrame,
    bridge_df: pd.DataFrame,
    leaks: list[LeakFinding],
    target_ym: str,
    compare_ym: str | None,
    currency_symbol: str = "₹",
) -> dict[str, Any]:
    """Assemble a compact, strictly verified JSON-serializable KPI packet."""
    row = cashflow_df[cashflow_df["year_month"] == target_ym].iloc[0]
    top_drivers = [
        {
            "category": str(r["category"]),
            "current": round(float(r["current_spend"]), 2),
            "prior": round(float(r["prior_spend"]), 2),
            "delta": round(float(r["delta"]), 2),
        }
        for _, r in bridge_df.head(3).iterrows()
    ]
    top_leaks = [
        {
            "title": lk.title,
            "type": lk.leak_type,
            "monthly_impact": lk.monthly_impact,
            "annualized_impact": lk.annualized_impact,
            "detail": lk.detail,
        }
        for lk in leaks[:5]
    ]
    return {
        "currency_symbol": currency_symbol,
        "period": target_ym,
        "compare_period": compare_ym,
        "income": float(row["income"]),
        "net_spend": float(row["net_spend"]),
        "net_surplus": float(row["net_surplus"]),
        "investments": float(row["investments"]),
        "free_cash_after_sip": float(row["free_cash_after_sip"]),
        "savings_rate_pct": float(row["savings_rate_pct"]),
        "mom_spend_delta": float(row["mom_spend_delta"]) if pd.notna(row["mom_spend_delta"]) else None,
        "top_variance_drivers": top_drivers,
        "top_leaks": top_leaks,
        "total_annualized_leak_potential": round(sum(lk.annualized_impact for lk in leaks), 2),
    }


class GroundedBriefGenerator:
    """Produces executive bullets grounded strictly in pre-computed KPI facts."""

    def __init__(self, use_llm: bool = True) -> None:
        self.use_llm = use_llm
        self.api_key = os.getenv("SPENDWATCH_LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
        self.api_base = os.getenv("SPENDWATCH_LLM_BASE_URL", "https://api.openai.com/v1")
        self.model = os.getenv("SPENDWATCH_LLM_MODEL", "gpt-4o-mini")

    def generate(self, context: dict[str, Any]) -> tuple[list[str], str]:
        """Return (bullet_list, source_label) where source_label is 'llm' or 'deterministic'."""
        if self.use_llm and self.api_key:
            llm_bullets = self._try_llm(context)
            if llm_bullets:
                return llm_bullets, f"llm:{self.model}"
        return self._deterministic_bullets(context), "deterministic"

    def _try_llm(self, context: dict[str, Any]) -> list[str] | None:
        try:
            import httpx
        except ImportError:
            logger.warning("httpx not installed; falling back to deterministic executive brief.")
            return None

        prompt = (
            "Write exactly 4 concise, factual executive bullet points summarizing this monthly "
            "personal cash-flow report. Use ONLY numbers from the JSON below; never invent figures. "
            "Return plain JSON with key 'bullets' (list of 4 strings).\n\n"
            f"{json.dumps(context, ensure_ascii=False)}"
        )
        try:
            resp = httpx.post(
                f"{self.api_base.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": "You are a precise financial analytics assistant."},
                        {"role": "user", "content": prompt},
                    ],
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                },
                timeout=15.0,
            )
            resp.raise_for_status()
            payload = json.loads(resp.json()["choices"][0]["message"]["content"])
            bullets = payload.get("bullets")
            if isinstance(bullets, list) and all(isinstance(b, str) for b in bullets):
                return bullets[:5]
        except Exception as exc:  # pragma: no cover - network/API fallback
            logger.warning("LLM brief generation failed (%s); using deterministic fallback.", exc)
        return None

    def _deterministic_bullets(self, context: dict[str, Any]) -> list[str]:
        sym = context["currency_symbol"]
        bullets = [
            (
                f"In {context['period']}, net spending totaled {sym}{context['net_spend']:,.0f} "
                f"against {sym}{context['income']:,.0f} income — leaving a "
                f"{context['savings_rate_pct']:.1f}% savings rate ({sym}{context['net_surplus']:,.0f} "
                f"surplus before {sym}{context['investments']:,.0f} SIP investments)."
            )
        ]
        delta = context.get("mom_spend_delta")
        cmp_p = context.get("compare_period")
        drivers = context.get("top_variance_drivers", [])
        if delta is not None and cmp_p and drivers:
            direction = "rose" if delta >= 0 else "fell"
            top = drivers[0]
            sign = "+" if top["delta"] >= 0 else ""
            bullets.append(
                f"Total spending {direction} {sym}{abs(delta):,.0f} vs {cmp_p}, led by "
                f"{top['category']} ({sign}{sym}{top['delta']:,.0f})."
            )
        leaks = context.get("top_leaks", [])
        if leaks:
            first = leaks[0]
            bullets.append(
                f"Highest-impact leak: {first['title']} "
                f"(~{sym}{first['annualized_impact']:,.0f}/year impact). {first['detail']}"
            )
            total_leak = context["total_annualized_leak_potential"]
            bullets.append(
                f"Across all flagged leaks (price hikes, overlaps, duplicates, late-night creep, "
                f"and budget breaches), total annualized savings opportunity reaches ~{sym}{total_leak:,.0f}."
            )
        else:
            bullets.append("No major silent spend leaks or budget breaches were flagged this period.")
        return bullets
