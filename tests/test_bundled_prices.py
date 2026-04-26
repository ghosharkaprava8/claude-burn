"""Tests for _bundled_prices.py — TDD RED phase."""
import pytest


def test_bundled_prices_imports():
    from claude_burn._bundled_prices import BUNDLED_PRICES, PRICING_LAST_UPDATED
    assert BUNDLED_PRICES is not None
    assert PRICING_LAST_UPDATED == "2026-04-18"


def test_bundled_prices_count():
    from claude_burn._bundled_prices import BUNDLED_PRICES
    assert len(BUNDLED_PRICES) == 12


def test_bundled_prices_keys():
    from claude_burn._bundled_prices import BUNDLED_PRICES
    expected_models = {
        "claude-sonnet-4-6", "claude-sonnet-4-5", "claude-sonnet-4-7",
        "claude-sonnet-4-20250514",
        "claude-opus-4-20250514", "claude-opus-4-5", "claude-opus-4-6",
        "claude-opus-4-7",
        "claude-haiku-4-5", "claude-3-7-sonnet-20250219",
        "claude-3-5-haiku-20241022", "claude-3-haiku-20240307",
    }
    assert set(BUNDLED_PRICES.keys()) == expected_models


def test_bundled_prices_fields():
    from claude_burn._bundled_prices import BUNDLED_PRICES
    required_keys = {"input", "output", "cache_creation", "cache_read"}
    for model, prices in BUNDLED_PRICES.items():
        assert set(prices.keys()) == required_keys, f"Missing keys for {model}"


def test_sonnet_4_6_rates():
    from claude_burn._bundled_prices import BUNDLED_PRICES
    p = BUNDLED_PRICES["claude-sonnet-4-6"]
    assert abs(p["input"] - 3.00 / 1_000_000) < 1e-12
    assert abs(p["output"] - 15.00 / 1_000_000) < 1e-12
    assert abs(p["cache_creation"] - 3.75 / 1_000_000) < 1e-12
    assert abs(p["cache_read"] - 0.30 / 1_000_000) < 1e-12


def test_haiku_4_5_rates():
    from claude_burn._bundled_prices import BUNDLED_PRICES
    p = BUNDLED_PRICES["claude-haiku-4-5"]
    assert abs(p["input"] - 1.00 / 1_000_000) < 1e-12
    assert abs(p["output"] - 5.00 / 1_000_000) < 1e-12
