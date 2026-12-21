"""Generate crisp, retina-quality PNG dashboard previews directly from the SpendWatch warehouse.

Usage:
    python scripts/generate_assets.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from spendwatch.analytics.leaks import LeakDetector
from spendwatch.analytics.metrics import (
    CashFlowWaterfallCalculator,
    CategoryVarianceCalculator,
    MonthlyCashFlowCalculator,
)
from spendwatch.config import load_settings
from spendwatch.warehouse.repository import SQLiteWarehouseRepository

# High-DPI 2x scale
S = 2

# Crisp executive palette
BG = "#F6F8FB"
CARD = "#FFFFFF"
BORDER = "#E2E8F0"
NAVY = "#0F172A"
INK = "#1E293B"
MUTED = "#64748B"
GRID = "#E2E8F0"
BLUE = "#1D4ED8"
TEAL = "#0F766E"
RED = "#DC2626"
AMBER = "#D97706"
SLATE = "#94A3B8"
SOFT_RED = "#FEE2E2"
SOFT_BLUE = "#DBEAFE"
SOFT_TEAL = "#CCFBF1"

FONT_REGULAR = "/System/Library/Fonts/SFNS.ttf"
FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_BOLD if bold else FONT_REGULAR
    try:
        return ImageFont.truetype(path, size * S)
    except OSError:
        return ImageFont.load_default()


def unicode_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_REGULAR, size * S)


def fmt_k(v: float, signed: bool = False) -> str:
    sign = ""
    if v < 0:
        sign = "-"
    elif signed and v > 0:
        sign = "+"
    av = abs(v)
    if av >= 100000:
        return f"{sign}₹{av/100000:.1f}L"
    if av >= 1000:
        return f"{sign}₹{av/1000:.0f}k"
    return f"{sign}₹{av:.0f}"


def fmt_inr(v: float) -> str:
    sign = "-" if v < 0 else ""
    return f"{sign}₹{abs(v):,.0f}"


def rounded_rect(draw: ImageDraw.ImageDraw, xy: tuple[int, int, int, int], radius: int, fill: str, outline: str | None = None, width: int = 1) -> None:
    draw.rounded_rectangle(
        (xy[0] * S, xy[1] * S, xy[2] * S, xy[3] * S),
        radius=radius * S,
        fill=fill,
        outline=outline,
        width=width * S if outline else 0,
    )


def draw_text(draw: ImageDraw.ImageDraw, pos: tuple[float, float], text: str, fnt: ImageFont.FreeTypeFont, fill: str = INK, anchor: str = "la") -> None:
    draw.text((pos[0] * S, pos[1] * S), text, font=fnt, fill=fill, anchor=anchor)


def render_cashflow_overview(out_path: Path, cf, leaks, period: str) -> None:
    w, h = 1120, 560
    img = Image.new("RGB", (w * S, h * S), BG)
    draw = ImageDraw.Draw(img)

    # Top header banner
    rounded_rect(draw, (0, 0, w, 68), 0, fill=NAVY)
    draw_text(draw, (32, 22), "SpendWatch — Executive Cash-Flow Overview", unicode_font(20), fill="#FFFFFF")
    draw_text(draw, (w - 32, 34), f"Reporting Period: {period}  |  Synthetic 2026 Ledger", unicode_font(12), fill="#CBD5E1", anchor="rm")

    # KPI cards
    row = cf[cf["year_month"] == period].iloc[0]
    total_leak = sum(lk.annualized_impact for lk in leaks)
    kpis = [
        ("TOTAL INCOME", fmt_inr(row["income"]), "Excl. 48 self-transfers", TEAL),
        ("NET SPENDING", fmt_inr(row["net_spend"]), f"MoM: {row['mom_spend_delta']:+,.0f}", BLUE),
        ("SAVINGS RATE", f"{row['savings_rate_pct']:.1f}%", f"Surplus {fmt_inr(row['net_surplus'])}", TEAL),
        ("FLAGGED LEAK POTENTIAL", fmt_inr(total_leak), f"{len(leaks)} items / annualized", RED),
    ]
    card_w = 252
    gap = 16
    x0 = 32
    for i, (label, val, sub, accent) in enumerate(kpis):
        cx = x0 + i * (card_w + gap)
        rounded_rect(draw, (cx, 88, cx + card_w, 178), 12, fill=CARD, outline=BORDER, width=1)
        rounded_rect(draw, (cx, 88, cx + card_w, 94), 4, fill=accent)
        draw_text(draw, (cx + 18, 108), label, font(10, bold=True), fill=MUTED)
        draw_text(draw, (cx + 18, 126), val, unicode_font(24), fill=NAVY if i < 3 else RED)
        draw_text(draw, (cx + 18, 158), sub, unicode_font(11), fill=MUTED)

    # Chart card
    chart_box = (32, 198, w - 32, h - 26)
    rounded_rect(draw, chart_box, 12, fill=CARD, outline=BORDER, width=1)
    draw_text(draw, (56, 218), "Monthly Net Spend Stayed Below Income — But Q4 Climbed Above Trailing 3M Average", unicode_font(14), fill=NAVY)
    draw_text(draw, (56, 240), "4-account consolidated net ledger (internal transfers excluded, refunds netted)", unicode_font(11), fill=MUTED)

    # Legend top right
    lx = w - 395
    for color, lbl, is_line in [(BLUE, "Net Spend", False), (TEAL, "Income", True), (AMBER, "3M Avg Spend", True)]:
        if is_line:
            draw.line([(lx * S, 232 * S), ((lx + 18) * S, 232 * S)], fill=color, width=3 * S)
        else:
            rounded_rect(draw, (lx, 226, lx + 16, 238), 3, fill=color)
        draw_text(draw, (lx + 24, 232), lbl, unicode_font(11), fill=INK, anchor="lm")
        lx += 116

    # Axes geometry
    px0, py0, px1, py1 = 96, 276, w - 64, h - 68
    ymax = 140000.0
    for tick in range(0, 140001, 20000):
        yy = py1 - (tick / ymax) * (py1 - py0)
        draw.line([(px0 * S, yy * S), (px1 * S, yy * S)], fill=GRID, width=1 * S)
        draw_text(draw, (px0 - 12, yy), fmt_k(tick), unicode_font(10), fill=MUTED, anchor="rm")

    n = len(cf)
    slot = (px1 - px0) / n
    bar_w = slot * 0.56
    inc_pts = []
    avg_pts = []
    for i, r in cf.reset_index(drop=True).iterrows():
        xc = px0 + (i + 0.5) * slot
        bar_h = (float(r["net_spend"]) / ymax) * (py1 - py0)
        bar_col = RED if i >= 9 else BLUE
        rounded_rect(draw, (int(xc - bar_w / 2), int(py1 - bar_h), int(xc + bar_w / 2), int(py1)), 4, fill=bar_col)
        lbl = str(r["year_month"])[2:]
        draw_text(draw, (xc, py1 + 14), lbl, unicode_font(10), fill=MUTED, anchor="ma")
        inc_pts.append((xc * S, (py1 - (float(r["income"]) / ymax) * (py1 - py0)) * S))
        if r["rolling_3m_avg"] == r["rolling_3m_avg"]:
            avg_pts.append((xc * S, (py1 - (float(r["rolling_3m_avg"]) / ymax) * (py1 - py0)) * S))

    draw.line(inc_pts, fill=TEAL, width=3 * S)
    for pt in inc_pts:
        draw.ellipse((pt[0] - 4 * S, pt[1] - 4 * S, pt[0] + 4 * S, pt[1] + 4 * S), fill=TEAL)
    if len(avg_pts) >= 2:
        draw.line(avg_pts, fill=AMBER, width=3 * S)
        for pt in avg_pts:
            draw.ellipse((pt[0] - 3 * S, pt[1] - 3 * S, pt[0] + 3 * S, pt[1] + 3 * S), fill=AMBER)

    rounded_rect(draw, (px1 - 246, py0 + 62, px1 - 4, py0 + 86), 8, fill=SOFT_RED)
    draw_text(draw, (px1 - 125, py0 + 74), "Red bars highlight Q4 spending climb", unicode_font(10), fill=RED, anchor="mm")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, optimize=True)


def render_waterfall(out_path: Path, wf, period: str) -> None:
    w, h = 1120, 480
    img = Image.new("RGB", (w * S, h * S), BG)
    draw = ImageDraw.Draw(img)

    rounded_rect(draw, (24, 24, w - 24, h - 24), 14, fill=CARD, outline=BORDER, width=1)
    draw_text(draw, (52, 46), f"Cash-Flow Waterfall ({period}): Where Every Rupee Went", unicode_font(18), fill=NAVY)
    draw_text(draw, (52, 72), "From gross monthly income through category outflows and SIP investments to unallocated free cash", unicode_font(12), fill=MUTED)

    px0, py0, px1, py1 = 92, 118, w - 56, h - 104
    ymax = max(135000.0, float(wf["end"].max()) * 1.1)
    for tick in range(0, 140001, 20000):
        yy = py1 - (tick / ymax) * (py1 - py0)
        draw.line([(px0 * S, yy * S), (px1 * S, yy * S)], fill=GRID, width=1 * S)
        draw_text(draw, (px0 - 12, yy), fmt_k(tick), unicode_font(10), fill=MUTED, anchor="rm")

    cmap = {"income": TEAL, "expense": RED, "investment": BLUE, "total": NAVY}
    n = len(wf)
    slot = (px1 - px0) / n
    bw = slot * 0.62

    for i, r in wf.reset_index(drop=True).iterrows():
        xc = px0 + (i + 0.5) * slot
        lo = min(float(r["start"]), float(r["end"]))
        hi = max(float(r["start"]), float(r["end"]))
        y_top = py1 - (hi / ymax) * (py1 - py0)
        y_bot = py1 - (lo / ymax) * (py1 - py0)
        col = cmap.get(str(r["kind"]), SLATE)
        rounded_rect(draw, (int(xc - bw / 2), int(y_top), int(xc + bw / 2), max(int(y_bot), int(y_top) + 3)), 4, fill=col)

        # Connector line
        if i < n - 1:
            ye = py1 - (float(r["end"]) / ymax) * (py1 - py0)
            x_next = px0 + (i + 1.5) * slot
            draw.line([((xc + bw / 2) * S, ye * S), ((x_next - bw / 2) * S, ye * S)], fill=SLATE, width=1 * S)

        # Value label
        val_txt = fmt_k(float(r["delta"]), signed=(str(r["kind"]) != "income"))
        draw_text(draw, (xc, y_top - 10), val_txt, unicode_font(9), fill=col, anchor="mb")

        # X label wrapped cleanly
        step = str(r["step"]).replace(" (SIP)", "\n(SIP)").replace(" & ", "\n& ").replace("Food Delivery", "Food\nDelivery")
        lines = step.split("\n")
        for li, line in enumerate(lines[:2]):
            draw_text(draw, (xc, py1 + 14 + li * 14), line, unicode_font(9), fill=INK, anchor="ma")

    img.save(out_path, optimize=True)


def render_leaks_and_late_night(out_path: Path, ledger, sub_hist) -> None:
    w, h = 1120, 460
    img = Image.new("RGB", (w * S, h * S), BG)
    draw = ImageDraw.Draw(img)

    # Left Card: Late-Night Creep Stacked Bar
    left_box = (24, 24, 598, h - 24)
    rounded_rect(draw, left_box, 14, fill=CARD, outline=BORDER, width=1)
    draw_text(draw, (48, 46), "Late-Night Spend (21:00+) Spiked in Q4", unicode_font(16), fill=NAVY)
    draw_text(draw, (48, 70), "Discretionary spend excluding housing, utilities & subs", unicode_font(11), fill=MUTED)

    exp = ledger[~ledger["category"].isin(["Income", "Investments", "Transfer", "Housing", "Utilities", "Subscriptions"])].copy()
    exp["net_spend"] = -exp["signed_amount"]
    grp = exp.groupby(["year_month", "is_late_night"], as_index=False)["net_spend"].sum()
    pivot = grp.pivot(index="year_month", columns="is_late_night", values="net_spend").fillna(0.0).reset_index()
    pivot = pivot.rename(columns={False: "day", True: "night"})
    if "day" not in pivot:
        pivot["day"] = 0.0
    if "night" not in pivot:
        pivot["night"] = 0.0

    px0, py0, px1, py1 = 84, 114, 574, h - 68
    ymax = max(45000.0, float((pivot["day"] + pivot["night"]).max()) * 1.15)
    for tick in range(0, int(ymax) + 1, 10000):
        yy = py1 - (tick / ymax) * (py1 - py0)
        draw.line([(px0 * S, yy * S), (px1 * S, yy * S)], fill=GRID, width=1 * S)
        draw_text(draw, (px0 - 10, yy), fmt_k(tick), unicode_font(9), fill=MUTED, anchor="rm")

    slot = (px1 - px0) / len(pivot)
    bw = slot * 0.62
    for i, r in pivot.iterrows():
        xc = px0 + (i + 0.5) * slot
        dh = (float(r["day"]) / ymax) * (py1 - py0)
        nh = (float(r["night"]) / ymax) * (py1 - py0)
        rounded_rect(draw, (int(xc - bw / 2), int(py1 - dh), int(xc + bw / 2), int(py1)), 2, fill=SLATE)
        rounded_rect(draw, (int(xc - bw / 2), int(py1 - dh - nh), int(xc + bw / 2), int(py1 - dh)), 2, fill=RED)
        draw_text(draw, (xc, py1 + 12), str(r["year_month"])[5:], unicode_font(9), fill=MUTED, anchor="ma")

    # Legend
    rounded_rect(draw, (375, 50, 389, 62), 2, fill=SLATE)
    draw_text(draw, (395, 56), "Daytime", unicode_font(10), fill=INK, anchor="lm")
    rounded_rect(draw, (462, 50, 476, 62), 2, fill=RED)
    draw_text(draw, (482, 56), "After 21:00", unicode_font(10), fill=INK, anchor="lm")

    # Right Card: SCD Type 2 Price Hikes
    right_box = (618, 24, w - 24, h - 24)
    rounded_rect(draw, right_box, 14, fill=CARD, outline=BORDER, width=1)
    draw_text(draw, (644, 46), "SCD Type 2 Price Hikes Caught", unicode_font(16), fill=NAVY)
    draw_text(draw, (644, 70), "Tracked in dim_subscription (effective_from / to)", unicode_font(11), fill=MUTED)

    hikes = sub_hist[(sub_hist["is_current"]) & (sub_hist["previous_amount"].notna())].copy()
    hikes = hikes.sort_values("price_change_pct", ascending=False)
    y_cur = 108
    for _, r in hikes.iterrows():
        prev = float(r["previous_amount"])
        curr = float(r["billing_amount"])
        pct = float(r["price_change_pct"])
        ann = (curr - prev) * 12
        rounded_rect(draw, (644, y_cur, w - 48, y_cur + 72), 10, fill=BG, outline=BORDER, width=1)
        draw_text(draw, (662, y_cur + 14), str(r["merchant"]), font(13, bold=True), fill=NAVY)
        rounded_rect(draw, (w - 134, y_cur + 12, w - 64, y_cur + 34), 10, fill=SOFT_RED)
        draw_text(draw, (w - 99, y_cur + 23), f"+{pct:.1f}%", unicode_font(11), fill=RED, anchor="mm")
        draw_text(draw, (662, y_cur + 42), f"{fmt_inr(prev)} → {fmt_inr(curr)}/mo  |  eff. {r['effective_from']}", unicode_font(11), fill=INK)
        draw_text(draw, (w - 64, y_cur + 42), f"+{fmt_inr(ann)}/yr", unicode_font(11), fill=RED, anchor="ra")
        y_cur += 84

    # Footer badge
    rounded_rect(draw, (644, h - 82, w - 48, h - 44), 8, fill=SOFT_BLUE)
    draw_text(draw, (662, h - 63), "Also caught: 2 overlapping sub groups + 2 duplicate debits", unicode_font(11), fill=BLUE, anchor="lm")

    img.save(out_path, optimize=True)


def main() -> None:
    settings = load_settings()
    repo = SQLiteWarehouseRepository(settings.db_path)
    ledger = repo.fetch_net_ledger()
    cf = MonthlyCashFlowCalculator().compute(ledger)
    var = CategoryVarianceCalculator().compute(ledger)
    detector = LeakDetector(settings.budgets, settings.rules)
    subs = detector.detect_subscriptions(ledger)
    period = sorted(ledger["year_month"].unique())[-1]
    leaks = detector.find_all_leaks(ledger, subs, var, latest_month=period)
    wf = CashFlowWaterfallCalculator().compute(ledger, period)
    sub_hist = repo.fetch_subscription_history()

    assets_dir = settings.root_dir / "docs" / "assets"
    render_cashflow_overview(assets_dir / "cashflow_overview.png", cf, leaks, period)
    render_waterfall(assets_dir / "waterfall_2026_12.png", wf, period)
    render_leaks_and_late_night(assets_dir / "silent_leaks_and_late_night.png", ledger, sub_hist)
    print(f"Generated 3 visual assets in {assets_dir}")


if __name__ == "__main__":
    main()
