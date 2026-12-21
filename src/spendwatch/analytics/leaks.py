"""Silent spend-leak detection suite.

Detects:
1. Recurring subscriptions and chronological price hikes (for SCD Type 2 tracking)
2. Overlapping subscriptions within the same functional group
3. Duplicate accidental charges flagged during normalization
4. Late-night impulse spending creep vs earlier baseline
5. Category budget breaches and statistical MoM spikes
"""

from __future__ import annotations

from datetime import timedelta

import pandas as pd

from spendwatch.config import BudgetsConfig, RulesConfig
from spendwatch.domain.models import LeakFinding, SubscriptionRecord


class LeakDetector:
    """Surfaces prioritized, financially quantified spend leaks."""

    def __init__(self, budgets: BudgetsConfig, rules: RulesConfig) -> None:
        self.budgets = budgets
        self.rules = rules
        self.thresholds = budgets.thresholds

    def detect_subscriptions(self, ledger: pd.DataFrame) -> list[SubscriptionRecord]:
        """Identify recurring monthly charges and build SCD Type 2 version history."""
        if ledger.empty:
            return []
        debits = ledger[
            (ledger["direction"] == "debit")
            & (~ledger["category"].isin(["Income", "Housing", "Investments", "Transfer"]))
        ].copy()
        if debits.empty:
            return []

        records: list[SubscriptionRecord] = []
        min_occ = self.thresholds.subscription_min_occurrences
        min_gap = self.thresholds.subscription_interval_min_days
        max_gap = self.thresholds.subscription_interval_max_days

        for (merchant, account_code), grp in debits.groupby(["merchant", "account_code"]):
            grp = grp.sort_values("full_date")
            if len(grp) < min_occ:
                continue
            gaps = grp["full_date"].diff().dt.days.dropna()
            monthly_ratio = float(((gaps >= min_gap) & (gaps <= max_gap)).mean())
            if monthly_ratio < 0.7:
                continue

            # Collapse consecutive charges of the same price tier into SCD2 versions
            versions: list[SubscriptionRecord] = []
            prev_amount: float | None = None
            for _, row in grp.iterrows():
                amt = round(float(row["amount"]), 2)
                dt = row["full_date"].date()
                if not versions:
                    versions.append(
                        SubscriptionRecord(
                            merchant=str(merchant),
                            account_code=str(account_code),
                            billing_amount=amt,
                            previous_amount=None,
                            price_change_pct=None,
                            effective_from=dt,
                            effective_to=None,
                            is_current=True,
                            occurrences=1,
                        )
                    )
                    prev_amount = amt
                elif prev_amount is not None and abs(amt - prev_amount) >= 1.0:
                    versions[-1].effective_to = dt - timedelta(days=1)
                    versions[-1].is_current = False
                    pct = round(((amt - prev_amount) / prev_amount) * 100.0, 2) if prev_amount > 0 else None
                    versions.append(
                        SubscriptionRecord(
                            merchant=str(merchant),
                            account_code=str(account_code),
                            billing_amount=amt,
                            previous_amount=prev_amount,
                            price_change_pct=pct,
                            effective_from=dt,
                            effective_to=None,
                            is_current=True,
                            occurrences=1,
                        )
                    )
                    prev_amount = amt
                else:
                    versions[-1].occurrences += 1

            # Ignore volatile non-fixed utilities/bills with >3 price tiers
            if len(versions) > 3:
                continue
            records.extend(versions)

        return records

    def find_all_leaks(
        self,
        ledger: pd.DataFrame,
        subscriptions: list[SubscriptionRecord],
        variance_df: pd.DataFrame,
        latest_month: str | None = None,
    ) -> list[LeakFinding]:
        """Run every leak detector and return findings sorted by annualized impact."""
        sym = self.budgets.currency_symbol
        findings: list[LeakFinding] = []
        active_subs = [s for s in subscriptions if s.is_current]

        # 1. Silent subscription price hikes
        for sub in active_subs:
            if sub.previous_amount is not None and sub.billing_amount > sub.previous_amount:
                pct = sub.price_change_pct or 0.0
                if pct >= self.thresholds.price_hike_min_pct:
                    diff = round(sub.billing_amount - sub.previous_amount, 2)
                    findings.append(
                        LeakFinding(
                            leak_type="price_hike",
                            severity="high" if pct >= 20 else "medium",
                            title=f"{sub.merchant} quietly increased by {pct:.1f}%",
                            merchant_or_category=sub.merchant,
                            monthly_impact=diff,
                            annualized_impact=round(diff * 12, 2),
                            detail=(
                                f"Billing rose from {sym}{sub.previous_amount:,.0f} to "
                                f"{sym}{sub.billing_amount:,.0f} effective {sub.effective_from.isoformat()}."
                            ),
                        )
                    )

        # 2. Overlapping subscriptions
        active_by_merchant = {s.merchant: s for s in active_subs}
        for group_name, merchants in self.rules.overlapping_subscription_groups.items():
            present = [active_by_merchant[m] for m in merchants if m in active_by_merchant]
            if len(present) > 1:
                sorted_subs = sorted(present, key=lambda s: s.billing_amount)
                # Potential saving if user keeps only their single favorite (median/max)
                redundant_cost = round(sum(s.billing_amount for s in sorted_subs[:-1]), 2)
                names = ", ".join(f"{s.merchant} ({sym}{s.billing_amount:,.0f})" for s in present)
                findings.append(
                    LeakFinding(
                        leak_type="overlapping_subscription",
                        severity="medium",
                        title=f"{len(present)} overlapping {group_name} subscriptions",
                        merchant_or_category=group_name,
                        monthly_impact=redundant_cost,
                        annualized_impact=round(redundant_cost * 12, 2),
                        detail=f"Active simultaneously: {names}. Consolidating saves up to {sym}{redundant_cost:,.0f}/mo.",
                    )
                )

        # 3. Duplicate accidental charges
        if not ledger.empty and "is_potential_dup" in ledger.columns:
            dups = ledger[ledger["is_potential_dup"]]
            for _, row in dups.iterrows():
                amt = round(float(row["amount"]), 2)
                findings.append(
                    LeakFinding(
                        leak_type="duplicate_charge",
                        severity="high",
                        title=f"Possible duplicate debit at {row['merchant']}",
                        merchant_or_category=str(row["merchant"]),
                        monthly_impact=amt,
                        annualized_impact=amt,
                        detail=(
                            f"Charged {sym}{amt:,.2f} on {row['txn_timestamp']:%Y-%m-%d %H:%M} "
                            f"within {self.thresholds.duplicate_window_hours}h of prior identical charge."
                        ),
                    )
                )

        # 4. Late-night impulse spend creep (latest 3 months vs earlier months)
        if not ledger.empty and "is_late_night" in ledger.columns:
            late = ledger[
                ledger["is_late_night"]
                & (~ledger["category"].isin(["Income", "Investments", "Transfer", "Utilities", "Housing", "Subscriptions"]))
            ].copy()
            late["net_spend"] = -late["signed_amount"]
            months = sorted(ledger["year_month"].unique())
            if len(months) >= 6:
                recent_months = set(months[-3:])
                base_months = set(months[:-3])
                recent_avg = float(late[late["year_month"].isin(recent_months)].groupby("year_month")["net_spend"].sum().reindex(recent_months, fill_value=0).mean())
                base_avg = float(late[late["year_month"].isin(base_months)].groupby("year_month")["net_spend"].sum().reindex(base_months, fill_value=0).mean())
                if base_avg > 0 and recent_avg > base_avg * 1.25:
                    delta = round(recent_avg - base_avg, 2)
                    pct = ((recent_avg - base_avg) / base_avg) * 100.0
                    findings.append(
                        LeakFinding(
                            leak_type="late_night_creep",
                            severity="high" if pct >= 50 else "medium",
                            title=f"Late-night spend (after {self.thresholds.late_night_hour_start}:00) up {pct:.0f}%",
                            merchant_or_category="Late-Night Discretionary",
                            monthly_impact=delta,
                            annualized_impact=round(delta * 12, 2),
                            detail=(
                                f"Recent 3-month avg {sym}{recent_avg:,.0f}/mo vs baseline "
                                f"{sym}{base_avg:,.0f}/mo."
                            ),
                        )
                    )

        # 5. Latest-month budget breaches & statistical z-score spikes
        if not variance_df.empty:
            target_ym = latest_month or str(variance_df["year_month"].max())
            current = variance_df[variance_df["year_month"] == target_ym]
            for _, row in current.iterrows():
                budget = float(row["monthly_budget"])
                variance = float(row["budget_variance"])
                if budget > 0 and variance > 250:
                    findings.append(
                        LeakFinding(
                            leak_type="budget_breach",
                            severity="high" if variance > budget * 0.35 else "medium",
                            title=f"{row['category']} exceeded budget in {target_ym}",
                            merchant_or_category=str(row["category"]),
                            monthly_impact=round(variance, 2),
                            annualized_impact=round(variance * 12, 2),
                            detail=(
                                f"Spent {sym}{row['net_spend']:,.0f} vs {sym}{budget:,.0f} budget "
                                f"(+{sym}{variance:,.0f})."
                            ),
                        )
                    )
                zscore = row.get("zscore_vs_3m")
                if pd.notna(zscore) and float(zscore) >= self.thresholds.anomaly_zscore_threshold:
                    avg3 = float(row["trailing_3m_avg"])
                    excess = max(0.0, round(float(row["net_spend"]) - avg3, 2))
                    findings.append(
                        LeakFinding(
                            leak_type="category_spike",
                            severity="low",
                            title=f"Unusual {row['category']} spike ({float(zscore):.1f}σ)",
                            merchant_or_category=str(row["category"]),
                            monthly_impact=excess,
                            annualized_impact=round(excess * 12, 2),
                            detail=(
                                f"{target_ym} spend ({sym}{row['net_spend']:,.0f}) sits {float(zscore):.1f}σ "
                                f"above trailing 3-month average ({sym}{avg3:,.0f})."
                            ),
                        )
                    )

        return sorted(findings, key=lambda f: f.annualized_impact, reverse=True)
