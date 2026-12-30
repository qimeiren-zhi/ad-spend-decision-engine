"""Pure mathematical decision engine (MATH_SPEC.md v1.6)."""

from .month_end import MonthEndSummaryResult, summarize_month_end
from .solver import evaluate

__all__ = ["evaluate", "summarize_month_end", "MonthEndSummaryResult"]
