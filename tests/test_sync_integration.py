"""Tests for billed-cost integration: sync command + analytics override."""
import json
import shutil
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from claude_burn import storage
from claude_burn.analytics import period_analytics
from claude_burn.cli import cli
from claude_burn.sources import console_api as ca
from claude_burn.sources.console_api import CostBucket, CostReport


FIXTURE = Path(__file__).parent / "fixtures" / "sample.jsonl"


@pytest.fixture
def isolated(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CLAUDE_BURN_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("CLAUDE_BURN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("ANTHROPIC_ADMIN_API_KEY", raising=False)
    return tmp_path


def _fake_report(start: date, end: date, total: float = 42.0) -> CostReport:
    return CostReport(
        period_start=start,
        period_end=end,
        total_usd=total,
        currency="USD",
        by_model={"claude-opus-4-7": total * 0.7, "claude-sonnet-4-6": total * 0.3},
        buckets=[],
        fetched_at="2026-04-27T00:00:00+00:00",
        raw_pages=1,
    )


def test_sync_cli_no_key(isolated):
    CliRunner().invoke(cli, ["init", "--no-backfill"])
    r = CliRunner().invoke(cli, ["sync"])
    assert r.exit_code == 2
    assert "admin API key" in r.output or "admin API key" in (r.stderr_bytes or b"").decode("utf-8", errors="ignore")


def test_sync_cli_writes_meta_and_overrides_analytics(isolated, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_ADMIN_API_KEY", "sk-fake")
    CliRunner().invoke(cli, ["init", "--no-backfill"])

    today = date.today()
    if today.day >= 1:
        start = today.replace(day=1)
    else:
        start = today
    from claude_burn.analytics import billing_period
    start, end = billing_period(reset_day=1)

    fake = _fake_report(start, end, total=42.0)
    with patch("claude_burn.cli.fetch_cost_report", return_value=fake):
        r = CliRunner().invoke(cli, ["sync"])
    assert r.exit_code == 0
    assert "$42.00" in r.output

    raw = storage.get_meta("billed_report")
    assert raw is not None
    data = json.loads(raw)
    assert data["total_usd"] == 42.0
    assert data["period_start"] == start.isoformat()

    a = period_analytics(reset_day=1)
    assert a.is_estimated is False
    assert a.total_cost_usd == pytest.approx(42.0)


def test_billed_only_used_when_period_matches(isolated):
    storage.init_db()
    storage.set_meta("billed_report", json.dumps({
        "period_start": "2024-01-01",
        "period_end": "2024-01-31",
        "total_usd": 999.0,
        "currency": "USD",
        "by_model": {"x": 999.0},
        "fetched_at": "x",
        "pages": 1,
    }))
    a = period_analytics(reset_day=1)
    assert a.is_estimated is True
    assert a.total_cost_usd != 999.0


def test_doctor_surfaces_billed(isolated, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_ADMIN_API_KEY", "sk-fake")
    CliRunner().invoke(cli, ["init", "--no-backfill"])
    from claude_burn.analytics import billing_period
    start, end = billing_period(reset_day=1)
    fake = _fake_report(start, end, total=12.34)
    with patch("claude_burn.cli.fetch_cost_report", return_value=fake):
        CliRunner().invoke(cli, ["sync"])
    r = CliRunner().invoke(cli, ["doctor", "--json"])
    info = json.loads(r.output)
    assert info["admin_api_key_set"] is True
    assert info["billed_cost_available"] is True
    assert info["billed_total_usd"] == 12.34
