import json
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.request import urlopen
from urllib.error import URLError

from claude_burn._bundled_prices import BUNDLED_PRICES


@dataclass
class CostResult:
    cost_usd: float
    is_approximate: bool
    model_key: str


LITELLM_PRICES_URL = (
    "https://raw.githubusercontent.com/BerriAI/litellm/main/"
    "model_prices_and_context_window.json"
)
CACHE_PATH = Path.home() / ".claude-burn" / "prices.json"
CACHE_MAX_AGE_SECONDS = 24 * 3600  # 24h auto-refresh

_ACTIVE_PRICES: Optional[dict] = None
_WARNED_MODELS: set[str] = set()


def _ensure_prices() -> dict:
    global _ACTIVE_PRICES
    if _ACTIVE_PRICES is None:
        _ACTIVE_PRICES = load_prices()
    return _ACTIVE_PRICES


def normalize_model(model: str) -> str:
    for prefix in ("us.anthropic.", "anthropic."):
        if model.startswith(prefix):
            model = model[len(prefix):]
    if model.endswith("-v1:0"):
        model = model[:-5]
    return model


def get_price(model: str, prices: Optional[dict] = None) -> Optional[dict]:
    if prices is None:
        prices = _ensure_prices()
    normalized = normalize_model(model)
    if normalized in prices:
        return prices[normalized]
    for key in prices:
        if normalized.startswith(key):
            return prices[key]
    return None


def calc_cost(
    input_tokens: int,
    output_tokens: int,
    cache_creation_tokens: int,
    cache_read_tokens: int,
    model: str,
) -> CostResult:
    price = get_price(model)
    is_approximate = price is None
    if is_approximate:
        if model not in _WARNED_MODELS:
            _WARNED_MODELS.add(model)
            if sys.stderr.isatty():
                print(
                    f"[claude-burn] warning: unknown model '{model}', cost is approximate",
                    file=sys.stderr,
                )
        price = _ensure_prices().get("claude-sonnet-4-6", BUNDLED_PRICES["claude-sonnet-4-6"])
        model_key = "unknown"
    else:
        model_key = normalize_model(model)

    cost = (
        input_tokens * price["input"]
        + output_tokens * price["output"]
        + cache_creation_tokens * price["cache_creation"]
        + cache_read_tokens * price["cache_read"]
    )
    return CostResult(cost_usd=cost, is_approximate=is_approximate, model_key=model_key)


def _parse_litellm_prices(raw: dict) -> dict:
    result = dict(BUNDLED_PRICES)
    for key, val in raw.items():
        if not isinstance(val, dict):
            continue
        if not key.startswith("claude-"):
            continue
        input_price = val.get("input_cost_per_token")
        output_price = val.get("output_cost_per_token")
        if input_price is None or output_price is None:
            continue
        result[key] = {
            "input": float(input_price),
            "output": float(output_price),
            "cache_creation": float(val.get("cache_creation_input_token_cost") or input_price * 1.25),
            "cache_read": float(val.get("cache_read_input_token_cost") or input_price * 0.10),
        }
    return result


def load_prices() -> dict:
    if CACHE_PATH.exists():
        age = time.time() - CACHE_PATH.stat().st_mtime
        if age < CACHE_MAX_AGE_SECONDS:
            try:
                with open(CACHE_PATH) as f:
                    cached = json.load(f)
                return _parse_litellm_prices(cached)
            except (json.JSONDecodeError, KeyError, OSError):
                pass

    try:
        with urlopen(LITELLM_PRICES_URL, timeout=5) as resp:
            raw = json.loads(resp.read().decode())
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(CACHE_PATH, "w") as f:
            json.dump(raw, f)
        return _parse_litellm_prices(raw)
    except (URLError, OSError, json.JSONDecodeError, Exception):
        pass

    return dict(BUNDLED_PRICES)
