"""Tests for the Anthropic Admin API client."""
import json
from datetime import date
from unittest.mock import patch, MagicMock

import pytest

from claude_burn.sources import console_api as ca


def test_admin_key_present_env():
    assert ca.admin_key_present({"ANTHROPIC_ADMIN_API_KEY": "sk-x"}) is True
    assert ca.admin_key_present({"ANTHROPIC_ADMIN_API_KEY": ""}) is False
    assert ca.admin_key_present({}) is False


def test_fetch_cost_report_no_key_raises(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_ADMIN_API_KEY", raising=False)
    with pytest.raises(ca.AdminApiError):
        ca.fetch_cost_report(date(2026, 4, 1), date(2026, 4, 30))


def _fake_response(payload: dict):
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=MagicMock(read=lambda: json.dumps(payload).encode()))
    cm.__exit__ = MagicMock(return_value=False)
    return cm


def test_fetch_cost_report_single_page(monkeypatch):
    payload = {
        "data": [
            {
                "starting_at": "2026-04-01T00:00:00Z",
                "ending_at": "2026-04-02T00:00:00Z",
                "results": [
                    {"amount": "1.50", "currency": "USD", "model": "claude-opus-4-7", "description": "input"},
                    {"amount": "0.75", "currency": "USD", "model": "claude-sonnet-4-6", "description": "input"},
                ],
            }
        ],
        "has_more": False,
        "next_page": None,
    }
    with patch.object(ca, "urlopen", return_value=_fake_response(payload)) as m:
        rep = ca.fetch_cost_report(
            date(2026, 4, 1), date(2026, 4, 30), api_key="sk-test"
        )
    assert rep.total_usd == pytest.approx(2.25)
    assert rep.by_model["claude-opus-4-7"] == pytest.approx(1.50)
    assert rep.by_model["claude-sonnet-4-6"] == pytest.approx(0.75)
    assert rep.raw_pages == 1
    assert m.call_count == 1


def test_fetch_cost_report_paginates(monkeypatch):
    page1 = {
        "data": [{"starting_at": "x", "ending_at": "y", "results": [
            {"amount": "1.0", "currency": "USD", "model": "claude-opus-4-7"}
        ]}],
        "has_more": True,
        "next_page": "page-token-2",
    }
    page2 = {
        "data": [{"starting_at": "x", "ending_at": "y", "results": [
            {"amount": "2.0", "currency": "USD", "model": "claude-haiku-4-5"}
        ]}],
        "has_more": False,
        "next_page": None,
    }
    responses = iter([_fake_response(page1), _fake_response(page2)])
    with patch.object(ca, "urlopen", side_effect=lambda *a, **kw: next(responses)):
        rep = ca.fetch_cost_report(
            date(2026, 4, 1), date(2026, 4, 30), api_key="sk-test"
        )
    assert rep.total_usd == pytest.approx(3.0)
    assert rep.raw_pages == 2
    assert set(rep.by_model.keys()) == {"claude-opus-4-7", "claude-haiku-4-5"}
