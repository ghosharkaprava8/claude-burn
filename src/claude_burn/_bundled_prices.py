# src/claude_burn/_bundled_prices.py
# Hardcoded fallback pricing table. Used when LiteLLM cache is absent or stale.
# All rates are per-token USD (divide $/MTok by 1_000_000).
# last verified against Anthropic pricing: 2026-04-18

PRICING_LAST_UPDATED = "2026-04-18"

# Per-token USD prices
BUNDLED_PRICES: dict[str, dict[str, float]] = {
    "claude-sonnet-4-6": {
        "input":          3.00 / 1_000_000,
        "output":        15.00 / 1_000_000,
        "cache_creation": 3.75 / 1_000_000,
        "cache_read":     0.30 / 1_000_000,
    },
    "claude-sonnet-4-5": {
        "input":          3.00 / 1_000_000,
        "output":        15.00 / 1_000_000,
        "cache_creation": 3.75 / 1_000_000,
        "cache_read":     0.30 / 1_000_000,
    },
    "claude-sonnet-4-20250514": {
        "input":          3.00 / 1_000_000,
        "output":        15.00 / 1_000_000,
        "cache_creation": 3.75 / 1_000_000,
        "cache_read":     0.30 / 1_000_000,
    },
    "claude-opus-4-20250514": {
        "input":         15.00 / 1_000_000,
        "output":        75.00 / 1_000_000,
        "cache_creation":18.75 / 1_000_000,
        "cache_read":     1.50 / 1_000_000,
    },
    "claude-opus-4-5": {
        "input":          5.00 / 1_000_000,
        "output":        25.00 / 1_000_000,
        "cache_creation": 6.25 / 1_000_000,
        "cache_read":     0.50 / 1_000_000,
    },
    "claude-opus-4-6": {
        "input":          5.00 / 1_000_000,
        "output":        25.00 / 1_000_000,
        "cache_creation": 6.25 / 1_000_000,
        "cache_read":     0.50 / 1_000_000,
    },
    "claude-opus-4-7": {
        "input":          5.00 / 1_000_000,
        "output":        25.00 / 1_000_000,
        "cache_creation": 6.25 / 1_000_000,
        "cache_read":     0.50 / 1_000_000,
    },
    "claude-sonnet-4-7": {
        "input":          3.00 / 1_000_000,
        "output":        15.00 / 1_000_000,
        "cache_creation": 3.75 / 1_000_000,
        "cache_read":     0.30 / 1_000_000,
    },
    "claude-haiku-4-5": {
        "input":          1.00 / 1_000_000,
        "output":         5.00 / 1_000_000,
        "cache_creation": 1.25 / 1_000_000,
        "cache_read":     0.10 / 1_000_000,
    },
    "claude-3-7-sonnet-20250219": {
        "input":          3.00 / 1_000_000,
        "output":        15.00 / 1_000_000,
        "cache_creation": 3.75 / 1_000_000,
        "cache_read":     0.30 / 1_000_000,
    },
    "claude-3-5-haiku-20241022": {
        "input":          0.80 / 1_000_000,
        "output":         4.00 / 1_000_000,
        "cache_creation": 1.00 / 1_000_000,
        "cache_read":     0.08 / 1_000_000,
    },
    "claude-3-haiku-20240307": {
        "input":          0.25 / 1_000_000,
        "output":         1.25 / 1_000_000,
        "cache_creation": 0.30 / 1_000_000,
        "cache_read":     0.03 / 1_000_000,
    },
}
