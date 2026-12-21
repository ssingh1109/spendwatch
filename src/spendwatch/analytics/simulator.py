"""Interactive What-If savings & compounding simulator."""

from __future__ import annotations

from pydantic import BaseModel


class SimulationResult(BaseModel):
    """Projected financial impact of user-selected spending cuts."""

    monthly_delivery_savings: float
    monthly_dining_savings: float
    monthly_shopping_savings: float
    monthly_subscription_savings: float
    total_monthly_savings: float
    annual_savings: float
    projected_5yr_value: float
    expected_annual_return_pct: float


class SavingsSimulator:
    """Computes linear annual savings and compound future value of freed cash."""

    def simulate(
        self,
        avg_food_delivery: float,
        avg_dining: float,
        avg_shopping: float,
        food_cut_pct: float = 0.0,
        dining_cut_pct: float = 0.0,
        shopping_cut_pct: float = 0.0,
        cancelled_subs_monthly: float = 0.0,
        annual_return_pct: float = 10.0,
    ) -> SimulationResult:
        food_save = round(avg_food_delivery * (food_cut_pct / 100.0), 2)
        dining_save = round(avg_dining * (dining_cut_pct / 100.0), 2)
        shop_save = round(avg_shopping * (shopping_cut_pct / 100.0), 2)
        sub_save = round(max(0.0, cancelled_subs_monthly), 2)
        monthly = round(food_save + dining_save + shop_save + sub_save, 2)
        annual = round(monthly * 12, 2)

        r = (annual_return_pct / 100.0) / 12.0
        n = 60  # 5 years
        fv = monthly * (((1 + r) ** n - 1) / r) if r > 0 else monthly * n
        return SimulationResult(
            monthly_delivery_savings=food_save,
            monthly_dining_savings=dining_save,
            monthly_shopping_savings=shop_save,
            monthly_subscription_savings=sub_save,
            total_monthly_savings=monthly,
            annual_savings=annual,
            projected_5yr_value=round(fv, 2),
            expected_annual_return_pct=annual_return_pct,
        )
