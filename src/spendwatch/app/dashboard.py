"""Multi-page HoloViz Panel executive dashboard for SpendWatch.

Run with:
    panel serve src/spendwatch/app/dashboard.py --show
"""

from __future__ import annotations

import pandas as pd
import panel as pn
from bokeh.models import ColumnDataSource, HoverTool, NumeralTickFormatter
from bokeh.plotting import figure

from spendwatch.analytics.leaks import LeakDetector
from spendwatch.analytics.metrics import (
    CashFlowWaterfallCalculator,
    CategoryVarianceCalculator,
    MonthlyCashFlowCalculator,
    compute_spend_bridge,
)
from spendwatch.analytics.simulator import SavingsSimulator
from spendwatch.config import load_settings
from spendwatch.reporting.brief import GroundedBriefGenerator, build_kpi_context
from spendwatch.warehouse.repository import SQLiteWarehouseRepository

pn.extension("tabulator", sizing_mode="stretch_width")

PALETTE = {
    "navy": "#162033",
    "blue": "#1d4ed8",
    "teal": "#0f766e",
    "red": "#b91c1c",
    "amber": "#b45309",
    "slate": "#64748b",
    "light_bg": "#f6f8fb",
}


def _fmt_inr(val: float, sym: str) -> str:
    return f"{sym}{val:,.0f}"


def _build_cashflow_trend_plot(cf: pd.DataFrame, sym: str) -> pn.pane.Bokeh:
    src = ColumnDataSource(cf)
    p = figure(
        x_range=list(cf["year_month"]),
        height=310,
        title="Monthly Cash Flow: Income vs Net Spend (Trailing 3M Avg)",
        toolbar_location="above",
        tools="pan,wheel_zoom,reset,save",
    )
    p.vbar(x="year_month", top="net_spend", width=0.58, source=src, color=PALETTE["blue"], alpha=0.85, legend_label="Net Spend")
    p.line(x="year_month", y="income", source=src, line_width=2.5, color=PALETTE["teal"], legend_label="Income")
    p.line(x="year_month", y="rolling_3m_avg", source=src, line_width=2, line_dash="dashed", color=PALETTE["amber"], legend_label="3M Avg Spend")
    p.add_tools(HoverTool(tooltips=[("Month", "@year_month"), ("Income", f"{sym}@income{{0,0}}"), ("Net Spend", f"{sym}@net_spend{{0,0}}"), ("Savings %", "@savings_rate_pct{0.0}%")]))
    p.yaxis.formatter = NumeralTickFormatter(format="0,0")
    p.xaxis.major_label_orientation = 0.6
    p.legend.location = "top_left"
    p.legend.orientation = "horizontal"
    p.grid.grid_line_alpha = 0.3
    return pn.pane.Bokeh(p, sizing_mode="stretch_width")


def _build_waterfall_plot(wf: pd.DataFrame, period: str, sym: str) -> pn.pane.Bokeh:
    if wf.empty:
        return pn.pane.Bokeh(figure(height=300, title="No data"))
    df = wf.copy()
    df["bottom"] = df[["start", "end"]].min(axis=1)
    df["top"] = df[["start", "end"]].max(axis=1)
    color_map = {"income": PALETTE["teal"], "expense": PALETTE["red"], "investment": PALETTE["blue"], "total": PALETTE["navy"]}
    df["color"] = df["kind"].map(color_map)
    src = ColumnDataSource(df)
    p = figure(
        x_range=list(df["step"]),
        height=320,
        title=f"Cash-Flow Waterfall ({period}): Where Every Rupee Went",
        toolbar_location=None,
        tools="",
    )
    p.vbar(x="step", bottom="bottom", top="top", width=0.65, source=src, color="color", alpha=0.9)
    p.add_tools(HoverTool(tooltips=[("Step", "@step"), ("Amount", f"{sym}@delta{{+0,0}}"), ("Running Balance", f"{sym}@end{{0,0}}")]))
    p.yaxis.formatter = NumeralTickFormatter(format="0,0")
    p.xaxis.major_label_orientation = 0.65
    p.grid.grid_line_alpha = 0.3
    return pn.pane.Bokeh(p, sizing_mode="stretch_width")


def _build_bridge_plot(bridge: pd.DataFrame, current_ym: str, compare_ym: str, sym: str) -> pn.pane.Bokeh:
    if bridge.empty:
        return pn.pane.Bokeh(figure(height=280, title="Select a prior month to compare"))
    df = bridge.head(8).copy()
    df["color"] = df["delta"].apply(lambda d: PALETTE["red"] if d > 0 else PALETTE["teal"])
    src = ColumnDataSource(df)
    p = figure(
        y_range=list(df["category"])[::-1],
        height=300,
        title=f"Why Spend Moved: {compare_ym} → {current_ym} (By Category)",
        toolbar_location=None,
    )
    p.hbar(y="category", right="delta", height=0.62, source=src, color="color", alpha=0.88)
    p.add_tools(HoverTool(tooltips=[("Category", "@category"), ("Delta", f"{sym}@delta{{+0,0}}"), ("Prior", f"{sym}@prior_spend{{0,0}}"), ("Current", f"{sym}@current_spend{{0,0}}")]))
    p.xaxis.formatter = NumeralTickFormatter(format="+0,0")
    p.grid.grid_line_alpha = 0.3
    return pn.pane.Bokeh(p, sizing_mode="stretch_width")


def _build_late_night_plot(ledger: pd.DataFrame, sym: str) -> pn.pane.Bokeh:
    exp = ledger[~ledger["category"].isin(["Income", "Investments", "Transfer", "Housing", "Utilities", "Subscriptions"])].copy()
    exp["net_spend"] = -exp["signed_amount"]
    grp = exp.groupby(["year_month", "is_late_night"], as_index=False)["net_spend"].sum()
    pivot = grp.pivot(index="year_month", columns="is_late_night", values="net_spend").fillna(0.0).reset_index()
    pivot = pivot.rename(columns={False: "daytime", True: "late_night"})
    if "daytime" not in pivot:
        pivot["daytime"] = 0.0
    if "late_night" not in pivot:
        pivot["late_night"] = 0.0
    src = ColumnDataSource(pivot)
    p = figure(
        x_range=list(pivot["year_month"]),
        height=280,
        title="Discretionary Spend: Daytime vs Late-Night (After 21:00)",
        toolbar_location=None,
    )
    p.vbar_stack(["daytime", "late_night"], x="year_month", width=0.62, source=src, color=[PALETTE["slate"], PALETTE["red"]], legend_label=["Daytime", "Late-Night (21:00+)"])
    p.add_tools(HoverTool(tooltips=[("Month", "@year_month"), ("Daytime", f"{sym}@daytime{{0,0}}"), ("Late-Night", f"{sym}@late_night{{0,0}}")]))
    p.yaxis.formatter = NumeralTickFormatter(format="0,0")
    p.xaxis.major_label_orientation = 0.6
    p.legend.location = "top_left"
    p.legend.orientation = "horizontal"
    p.grid.grid_line_alpha = 0.3
    return pn.pane.Bokeh(p, sizing_mode="stretch_width")


def build_app() -> pn.template.FastListTemplate:
    """Construct and return the complete servable Panel dashboard."""
    settings = load_settings()
    sym = settings.budgets.currency_symbol
    repo = SQLiteWarehouseRepository(settings.db_path)

    ledger = repo.fetch_net_ledger()
    if ledger.empty:
        return pn.template.FastListTemplate(
            title="SpendWatch — No Data Loaded",
            main=[pn.pane.Alert("Run `spendwatch generate && spendwatch ingest` first to populate the warehouse.", alert_type="warning")],
        )

    cf_calc = MonthlyCashFlowCalculator()
    var_calc = CategoryVarianceCalculator()
    wf_calc = CashFlowWaterfallCalculator()
    leak_detector = LeakDetector(settings.budgets, settings.rules)
    brief_gen = GroundedBriefGenerator(use_llm=False)
    simulator = SavingsSimulator()

    months = sorted(ledger["year_month"].unique())
    accounts = ["All Accounts"] + sorted(ledger["account_name"].unique())
    month_sel = pn.widgets.Select(name="Reporting Month", options=months, value=months[-1])
    account_sel = pn.widgets.Select(name="Account Filter", options=accounts, value="All Accounts")

    # Simulator controls
    food_slider = pn.widgets.IntSlider(name="Cut Food Delivery (%)", start=0, end=80, step=5, value=30)
    dining_slider = pn.widgets.IntSlider(name="Cut Dining & Coffee (%)", start=0, end=80, step=5, value=20)
    shop_slider = pn.widgets.IntSlider(name="Cut Shopping (%)", start=0, end=80, step=5, value=15)
    sub_slider = pn.widgets.IntSlider(name=f"Cancel Overlapping Subs ({sym}/mo)", start=0, end=3000, step=100, value=600)
    return_slider = pn.widgets.FloatSlider(name="Assumed Annual Return (%)", start=4.0, end=15.0, step=0.5, value=10.0)

    subs_all = leak_detector.detect_subscriptions(ledger)
    sub_hist_df = repo.fetch_subscription_history()
    audit_df = repo.fetch_audit_log()

    @pn.depends(month_sel, account_sel)
    def overview_view(period: str, account: str) -> pn.Column:
        filtered = ledger if account == "All Accounts" else ledger[ledger["account_name"] == account]
        cf = cf_calc.compute(filtered)
        var = var_calc.compute(filtered)
        idx = months.index(period)
        cmp_ym = months[idx - 1] if idx > 0 else None
        leaks = leak_detector.find_all_leaks(filtered, subs_all, var, latest_month=period)

        row = cf[cf["year_month"] == period]
        if row.empty:
            return pn.Column(pn.pane.Alert("No transactions for selected filters.", alert_type="info"))
        r = row.iloc[0]
        annual_leak = sum(lk.annualized_impact for lk in leaks)

        kpi_row = pn.Row(
            pn.indicators.Number(name="Income", value=r["income"], format=f"{sym}{{value:,.0f}}", font_size="26pt", title_size="11pt"),
            pn.indicators.Number(name="Net Spend", value=r["net_spend"], format=f"{sym}{{value:,.0f}}", font_size="26pt", title_size="11pt", default_color=PALETTE["blue"]),
            pn.indicators.Number(name="Savings Rate", value=r["savings_rate_pct"], format="{value:.1f}%", font_size="26pt", title_size="11pt", default_color=PALETTE["teal"]),
            pn.indicators.Number(name="Annualized Leak Potential", value=annual_leak, format=f"{sym}{{value:,.0f}}", font_size="26pt", title_size="11pt", default_color=PALETTE["red"]),
        )

        bridge = compute_spend_bridge(var, period, cmp_ym) if cmp_ym else pd.DataFrame()
        ctx = build_kpi_context(cf, bridge, leaks, period, cmp_ym, sym)
        bullets, source = brief_gen.generate(ctx)
        brief_md = f"### Executive Takeaways *({source})*\n" + "\n".join(f"- {b}" for b in bullets)

        wf = wf_calc.compute(filtered, period)
        return pn.Column(
            kpi_row,
            pn.Card(pn.pane.Markdown(brief_md), title=f"Grounded Summary — {period}", collapsed=False),
            pn.Row(_build_cashflow_trend_plot(cf, sym), _build_waterfall_plot(wf, period, sym)),
        )

    @pn.depends(month_sel)
    def leaks_view(period: str) -> pn.Column:
        var = var_calc.compute(ledger)
        leaks = leak_detector.find_all_leaks(ledger, subs_all, var, latest_month=period)
        leak_df = pd.DataFrame([
            {
                "Severity": lk.severity.upper(),
                "Type": lk.leak_type,
                "Finding": lk.title,
                "Monthly Impact": lk.monthly_impact,
                "Annualized Impact": lk.annualized_impact,
                "Detail": lk.detail,
            }
            for lk in leaks
        ])
        return pn.Column(
            pn.pane.Markdown(f"### Prioritized Silent Spend Leaks — {period}"),
            pn.widgets.Tabulator(leak_df, pagination="local", page_size=12, show_index=False, theme="bootstrap4"),
            pn.Row(
                _build_late_night_plot(ledger, sym),
                pn.Column(
                    pn.pane.Markdown("### SCD Type 2 Subscription Price History"),
                    pn.widgets.Tabulator(sub_hist_df, show_index=False, page_size=10, theme="bootstrap4"),
                ),
            ),
        )

    @pn.depends(month_sel)
    def drivers_view(period: str) -> pn.Column:
        var = var_calc.compute(ledger)
        idx = months.index(period)
        cmp_ym = months[idx - 1] if idx > 0 else period
        bridge = compute_spend_bridge(var, period, cmp_ym)
        cur_var = var[var["year_month"] == period].sort_values("budget_variance", ascending=False)
        return pn.Column(
            _build_bridge_plot(bridge, period, cmp_ym, sym),
            pn.pane.Markdown(f"### Category Budget vs Actual & Statistical Z-Score ({period})"),
            pn.widgets.Tabulator(cur_var, show_index=False, theme="bootstrap4"),
        )

    @pn.depends(food_slider, dining_slider, shop_slider, sub_slider, return_slider)
    def simulator_view(food_pct: int, dining_pct: int, shop_pct: int, sub_amt: int, ret_pct: float) -> pn.Column:
        var = var_calc.compute(ledger)
        avgs = var.groupby("category")["net_spend"].mean().to_dict()
        res = simulator.simulate(
            avg_food_delivery=avgs.get("Food Delivery", 0.0),
            avg_dining=avgs.get("Dining & Coffee", 0.0),
            avg_shopping=avgs.get("Shopping", 0.0),
            food_cut_pct=food_pct,
            dining_cut_pct=dining_pct,
            shopping_cut_pct=shop_pct,
            cancelled_subs_monthly=sub_amt,
            annual_return_pct=ret_pct,
        )
        return pn.Column(
            pn.pane.Markdown("### What-If Savings & 5-Year Compounding Simulator"),
            pn.Row(
                pn.indicators.Number(name="Monthly Freed Cash", value=res.total_monthly_savings, format=f"{sym}{{value:,.0f}}", font_size="24pt", default_color=PALETTE["teal"]),
                pn.indicators.Number(name="Annual Savings", value=res.annual_savings, format=f"{sym}{{value:,.0f}}", font_size="24pt", default_color=PALETTE["blue"]),
                pn.indicators.Number(name=f"5-Yr Invested (@{ret_pct:.1f}%)", value=res.projected_5yr_value, format=f"{sym}{{value:,.0f}}", font_size="24pt", default_color=PALETTE["navy"]),
            ),
            pn.Row(
                pn.Column(food_slider, dining_slider, shop_slider),
                pn.Column(sub_slider, return_slider),
            ),
            pn.pane.Markdown(
                f"*Based on trailing monthly averages — Food Delivery: {_fmt_inr(avgs.get('Food Delivery', 0), sym)}, "
                f"Dining & Coffee: {_fmt_inr(avgs.get('Dining & Coffee', 0), sym)}, "
                f"Shopping: {_fmt_inr(avgs.get('Shopping', 0), sym)}.*"
            ),
        )

    dq_view = pn.Column(
        pn.pane.Markdown("### Warehouse Ingestion & Data-Quality Audit Log"),
        pn.widgets.Tabulator(audit_df, show_index=False, theme="bootstrap4"),
        pn.pane.Markdown(
            f"**Self-transfers excluded from net spend:** {repo.count_transfers()} rows  \n"
            f"**Refunds/reversals matched:** {int(ledger['is_refund'].sum())} rows  \n"
            f"**Potential duplicate debits flagged:** {int(ledger['is_potential_dup'].sum())} rows"
        ),
    )

    tabs = pn.Tabs(
        ("Executive Overview", overview_view),
        ("Silent Spend Leaks", leaks_view),
        ("Variance & Drivers", drivers_view),
        ("What-If Simulator", simulator_view),
        ("Data Quality & Audit", dq_view),
    )

    return pn.template.FastListTemplate(
        title="SpendWatch — Personal Cash-Flow & Silent Spend-Leak Auditor",
        sidebar=[
            pn.pane.Markdown("## Filters\nSlice insights by month and account."),
            month_sel,
            account_sel,
            pn.pane.Markdown(
                "---\n**Warehouse:** Star Schema (`dim_subscription` SCD Type 2)  \n"
                "**SQL Server DDL:** `sql/tsql/`  \n"
                "**Data:** Seeded Synthetic (2026)"
            ),
        ],
        main=[tabs],
        accent_base_color=PALETTE["blue"],
        header_background=PALETTE["navy"],
    )


if __name__.startswith("bokeh"):
    build_app().servable()
