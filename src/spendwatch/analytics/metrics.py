"""Reusable OOP metric calculators for cash-flow, waterfalls, and MoM variance."""

from __future__ import annotations

from abc import ABC, abstractmethod

import numpy as np
import pandas as pd


def _expense_mask(df: pd.DataFrame) -> pd.Series:
    return ~df["category"].isin(["Income", "Investments", "Transfer"])


class MetricCalculator(ABC):
    """Base contract for all reusable analytical metric modules."""

    @abstractmethod
    def compute(self, ledger: pd.DataFrame) -> pd.DataFrame:
        """Transform a net ledger DataFrame into a summarized analytical table."""


class MonthlyCashFlowCalculator(MetricCalculator):
    """Computes monthly income, net spend, investments, savings rate, and MoM deltas."""

    def compute(self, ledger: pd.DataFrame) -> pd.DataFrame:
        if ledger.empty:
            return pd.DataFrame()
        rows: list[dict[str, object]] = []
        for ym, grp in ledger.groupby("year_month", sort=True):
            income = float(grp.loc[(grp["category"] == "Income") & (grp["direction"] == "credit"), "amount"].sum())
            invested = float(grp.loc[(grp["category"] == "Investments") & (grp["direction"] == "debit"), "amount"].sum())
            exp = grp[_expense_mask(grp)]
            net_spend = float(-exp["signed_amount"].sum())
            essential = float(-exp.loc[exp["is_essential"], "signed_amount"].sum())
            discretionary = float(-exp.loc[~exp["is_essential"], "signed_amount"].sum())
            surplus = income - net_spend
            savings_rate = (surplus / income * 100.0) if income > 0 else 0.0
            rows.append(
                {
                    "year_month": ym,
                    "income": round(income, 2),
                    "net_spend": round(net_spend, 2),
                    "essential_spend": round(essential, 2),
                    "discretionary_spend": round(discretionary, 2),
                    "investments": round(invested, 2),
                    "net_surplus": round(surplus, 2),
                    "free_cash_after_sip": round(surplus - invested, 2),
                    "savings_rate_pct": round(savings_rate, 2),
                }
            )
        out = pd.DataFrame(rows)
        out["mom_spend_delta"] = out["net_spend"].diff().round(2)
        out["rolling_3m_avg"] = out["net_spend"].shift(1).rolling(3, min_periods=1).mean().round(2)
        return out


class CategoryVarianceCalculator(MetricCalculator):
    """Computes category-level monthly spend, budget variance, MoM change, and z-score."""

    def compute(self, ledger: pd.DataFrame) -> pd.DataFrame:
        if ledger.empty:
            return pd.DataFrame()
        exp = ledger[_expense_mask(ledger)].copy()
        exp["net_spend"] = -exp["signed_amount"]
        agg = (
            exp.groupby(["year_month", "category"], as_index=False)
            .agg(
                net_spend=("net_spend", "sum"),
                monthly_budget=("monthly_budget", "max"),
                txn_count=("transaction_id", "count"),
            )
            .sort_values(["category", "year_month"])
        )
        agg["net_spend"] = agg["net_spend"].round(2)
        agg["budget_variance"] = (agg["net_spend"] - agg["monthly_budget"]).round(2)
        agg["prev_month_spend"] = agg.groupby("category")["net_spend"].shift(1)
        agg["mom_delta"] = (agg["net_spend"] - agg["prev_month_spend"]).round(2)
        agg["mom_pct"] = np.where(
            agg["prev_month_spend"].fillna(0) > 0,
            ((agg["mom_delta"] / agg["prev_month_spend"]) * 100.0).round(1),
            np.nan,
        )
        trailing_mean = agg.groupby("category")["net_spend"].transform(
            lambda s: s.shift(1).rolling(3, min_periods=2).mean()
        )
        trailing_std = agg.groupby("category")["net_spend"].transform(
            lambda s: s.shift(1).rolling(3, min_periods=2).std(ddof=0)
        )
        agg["trailing_3m_avg"] = trailing_mean.round(2)
        agg["zscore_vs_3m"] = np.where(
            trailing_std.fillna(0) > 0,
            ((agg["net_spend"] - trailing_mean) / trailing_std).round(2),
            np.nan,
        )
        return agg.reset_index(drop=True)


class CashFlowWaterfallCalculator:
    """Builds a cash-flow waterfall table for a selected month."""

    def compute(self, ledger: pd.DataFrame, year_month: str) -> pd.DataFrame:
        month_df = ledger[ledger["year_month"] == year_month]
        if month_df.empty:
            return pd.DataFrame()
        income = float(month_df.loc[(month_df["category"] == "Income") & (month_df["direction"] == "credit"), "amount"].sum())
        invested = float(month_df.loc[(month_df["category"] == "Investments") & (month_df["direction"] == "debit"), "amount"].sum())
        exp = month_df[_expense_mask(month_df)].copy()
        exp["net_spend"] = -exp["signed_amount"]
        cat_totals = exp.groupby("category")["net_spend"].sum().sort_values(ascending=False)

        steps: list[dict[str, object]] = []
        running = income
        steps.append({"step": "Income", "delta": round(income, 2), "start": 0.0, "end": round(running, 2), "kind": "income"})
        for cat, amt in cat_totals.items():
            amt_f = round(float(amt), 2)
            start = running
            running -= amt_f
            steps.append({"step": str(cat), "delta": -amt_f, "start": round(start, 2), "end": round(running, 2), "kind": "expense"})
        if invested > 0:
            start = running
            running -= invested
            steps.append({"step": "Investments (SIP)", "delta": -round(invested, 2), "start": round(start, 2), "end": round(running, 2), "kind": "investment"})
        steps.append({"step": "Free Cash", "delta": round(running, 2), "start": 0.0, "end": round(running, 2), "kind": "total"})
        return pd.DataFrame(steps)


def compute_spend_bridge(variance_df: pd.DataFrame, current_ym: str, compare_ym: str) -> pd.DataFrame:
    """Decompose total monthly spend change between two months into category drivers."""
    cur = variance_df[variance_df["year_month"] == current_ym][["category", "net_spend"]].rename(columns={"net_spend": "current_spend"})
    prv = variance_df[variance_df["year_month"] == compare_ym][["category", "net_spend"]].rename(columns={"net_spend": "prior_spend"})
    merged = cur.merge(prv, on="category", how="outer").fillna(0.0)
    merged["delta"] = (merged["current_spend"] - merged["prior_spend"]).round(2)
    total_delta = float(merged["delta"].sum())
    merged["share_of_change_pct"] = (
        (merged["delta"] / total_delta * 100.0).round(1) if abs(total_delta) > 0.01 else 0.0
    )
    return merged.sort_values("delta", key=lambda s: s.abs(), ascending=False).reset_index(drop=True)
