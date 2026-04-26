# tests/test_pricing.py

import pytest
from claude_burn.pricing import calc_cost, get_price, normalize_model, CostResult
from claude_burn._bundled_prices import BUNDLED_PRICES


class TestNormalizeModel:
    """PRICE-03: Model name normalization"""

    def test_no_change_for_clean_name(self):
        assert normalize_model("claude-sonnet-4-6") == "claude-sonnet-4-6"

    def test_strips_us_anthropic_prefix(self):
        assert normalize_model("us.anthropic.claude-sonnet-4-6") == "claude-sonnet-4-6"

    def test_strips_anthropic_prefix(self):
        assert normalize_model("anthropic.claude-haiku-4-5") == "claude-haiku-4-5"

    def test_strips_v1_suffix(self):
        assert normalize_model("claude-haiku-4-5-v1:0") == "claude-haiku-4-5"

    def test_date_suffix_unchanged(self):
        # Date suffix is NOT stripped by normalize — handled by prefix-match in get_price
        assert normalize_model("claude-haiku-4-5-20251001") == "claude-haiku-4-5-20251001"


class TestGetPrice:
    """PRICE-03: Prefix-match for date-suffix variants"""

    def test_exact_match(self):
        p = get_price("claude-sonnet-4-6", BUNDLED_PRICES)
        assert p is not None
        assert p["input"] == pytest.approx(3.00 / 1_000_000)

    def test_prefix_match_date_suffix(self):
        """claude-haiku-4-5-20251001 must match claude-haiku-4-5 via prefix match."""
        p = get_price("claude-haiku-4-5-20251001", BUNDLED_PRICES)
        assert p is not None
        assert p["input"] == pytest.approx(1.00 / 1_000_000)

    def test_unknown_model_returns_none(self):
        p = get_price("completely-unknown-model-xyz", BUNDLED_PRICES)
        assert p is None

    def test_all_bundled_models_have_four_keys(self):
        """All 10 bundled models must have input, output, cache_creation, cache_read."""
        for model_key, prices in BUNDLED_PRICES.items():
            assert "input" in prices, f"{model_key} missing 'input'"
            assert "output" in prices, f"{model_key} missing 'output'"
            assert "cache_creation" in prices, f"{model_key} missing 'cache_creation'"
            assert "cache_read" in prices, f"{model_key} missing 'cache_read'"


class TestCalcCost:
    """PRICE-04, PRICE-05: Cost calculation and unknown model fallback"""

    def test_all_four_fields_included(self):
        """PRICE-04: Cost formula uses input, output, cache_creation, cache_read."""
        prices = BUNDLED_PRICES["claude-sonnet-4-6"]
        expected = (
            100 * prices["input"]
            + 500 * prices["output"]
            + 1000 * prices["cache_creation"]
            + 2000 * prices["cache_read"]
        )
        result = calc_cost(
            input_tokens=100,
            output_tokens=500,
            cache_creation_tokens=1000,
            cache_read_tokens=2000,
            model="claude-sonnet-4-6",
        )
        assert result.cost_usd == pytest.approx(expected, rel=1e-6)
        assert result.is_approximate is False
        assert result.model_key == "claude-sonnet-4-6"

    def test_zero_tokens_is_zero_cost(self):
        result = calc_cost(0, 0, 0, 0, "claude-sonnet-4-6")
        assert result.cost_usd == 0.0
        assert result.is_approximate is False

    def test_unknown_model_is_approximate(self):
        """PRICE-05: Unknown model → is_approximate=True, model_key='unknown'."""
        result = calc_cost(100, 100, 100, 100, "completely-unknown-model-xyz")
        assert result.is_approximate is True
        assert result.model_key == "unknown"
        assert result.cost_usd > 0  # still calculates a fallback cost

    def test_cache_creation_more_expensive_than_input(self):
        """Cache creation at 1.25x input rate must cost more per token than plain input."""
        result_input = calc_cost(1_000_000, 0, 0, 0, "claude-sonnet-4-6")
        result_cache_creation = calc_cost(0, 0, 1_000_000, 0, "claude-sonnet-4-6")
        assert result_cache_creation.cost_usd > result_input.cost_usd

    def test_cache_read_cheaper_than_input(self):
        """Cache read at 0.1x input rate must cost less per token than plain input."""
        result_input = calc_cost(1_000_000, 0, 0, 0, "claude-sonnet-4-6")
        result_cache_read = calc_cost(0, 0, 0, 1_000_000, "claude-sonnet-4-6")
        assert result_cache_read.cost_usd < result_input.cost_usd

    def test_haiku_cheaper_than_opus(self):
        """Haiku should cost less than Opus for same token counts."""
        haiku = calc_cost(100_000, 100_000, 0, 0, "claude-haiku-4-5")
        opus = calc_cost(100_000, 100_000, 0, 0, "claude-opus-4-20250514")
        assert haiku.cost_usd < opus.cost_usd
