"""Tests for compact + detail display."""
from datetime import date

from claude_burn.display import (
    compact_status,
    detail_report,
    fmt_dollars,
    fmt_tokens,
    last_only,
    warn_near_budget,
)
from claude_burn.models import (
    BudgetConfig,
    ModelBreakdown,
    PeriodAnalytics,
    StoredSession,
)


def _analytics(cost: float = 12.48, tokens: int = 18_400, models=None) -> PeriodAnalytics:
    return PeriodAnalytics(
        period_start=date(2026, 4, 1),
        period_end=date(2026, 4, 30),
        total_cost_usd=cost,
        total_tokens=tokens,
        session_count=3,
        is_estimated=True,
        by_model=models
        or [
            ModelBreakdown(model="sonnet", cost_usd=cost * 0.62, tokens=int(tokens * 0.62), cost_pct=62.0, token_pct=62.0),
            ModelBreakdown(model="haiku", cost_usd=cost * 0.38, tokens=int(tokens * 0.38), cost_pct=38.0, token_pct=38.0),
        ],
    )


def _last(tokens: int = 18_400, model: str = "claude-sonnet-4-6") -> StoredSession:
    return StoredSession(
        session_id="abc",
        project="p",
        last_seen="2026-04-20T10:00:00+00:00",
        model=model,
        input_tokens=tokens,
        output_tokens=0,
        cache_creation_tokens=0,
        cache_read_tokens=0,
        turn_count=4,
        cost_usd=0.34,
        is_estimated=True,
        transcript_path="",
    )


def test_fmt_dollars_estimated_prefix():
    assert fmt_dollars(12.5).startswith("~")


def test_fmt_tokens_units():
    assert fmt_tokens(500) == "500 tok"
    assert fmt_tokens(18_400) == "18.4k tok"
    assert "M" in fmt_tokens(2_500_000)


def test_compact_status_one_line_within_width():
    a = _analytics()
    b = BudgetConfig(monthly_usd=50.0, reset_day=1)
    line = compact_status(a, b, _last(), max_width=120)
    assert "\n" not in line
    assert "$" in line
    assert "%" in line
    assert "[" in line and "]" in line  # progress bar
    assert "last:" in line
    assert "sonnet" in line


def test_compact_status_no_budget_says_not_set():
    a = _analytics()
    b = BudgetConfig(monthly_usd=None, reset_day=1)
    line = compact_status(a, b, _last(), max_width=120)
    assert "not set" in line


def test_compact_status_two_lines_when_over_width():
    a = _analytics()
    b = BudgetConfig(monthly_usd=50.0, reset_day=1)
    line = compact_status(a, b, _last(), max_width=40)
    assert line.count("\n") == 1


def test_compact_status_at_most_two_lines_always():
    """Non-negotiable: never more than 2 lines."""
    a = _analytics()
    b = BudgetConfig(monthly_usd=50.0, reset_day=1)
    for w in (10, 20, 40, 80, 120, 200):
        line = compact_status(a, b, _last(), max_width=w)
        assert line.count("\n") <= 1, f"exceeded 2 lines at width={w}"


def test_warn_near_budget_thresholds():
    a90 = _analytics(cost=45.0)
    a75 = _analytics(cost=37.5)
    a_clean = _analytics(cost=10.0)
    a_over = _analytics(cost=55.0)
    b = BudgetConfig(monthly_usd=50.0)
    over_msg = warn_near_budget(a_over, b)
    msg90 = warn_near_budget(a90, b)
    msg75 = warn_near_budget(a75, b)
    assert over_msg and "over" in over_msg
    assert msg90 and "90" in msg90
    assert msg75 and "75" in msg75
    assert warn_near_budget(a_clean, b) is None


def test_warn_near_budget_no_budget():
    assert warn_near_budget(_analytics(), BudgetConfig(monthly_usd=None)) is None


def test_detail_report_includes_sections():
    out = detail_report(_analytics(), BudgetConfig(monthly_usd=50.0), _last())
    assert "current billing period" in out
    assert "by model" in out
    assert "last task" in out
    assert "estimated" in out


def test_detail_report_no_budget_section():
    out = detail_report(_analytics(), BudgetConfig(monthly_usd=None), _last())
    assert "not configured" in out


def test_last_only_no_data():
    assert "no task" in last_only(None)


def test_last_only_with_data():
    out = last_only(_last())
    assert "tok" in out
    assert "(est)" in out
