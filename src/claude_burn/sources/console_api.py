"""Anthropic Admin API client — fetches actual billed cost.

Requires an admin API key (sk-ant-admin01-...) created at console.anthropic.com.
Read from environment variable ANTHROPIC_ADMIN_API_KEY by default.

Endpoint: GET https://api.anthropic.com/v1/organizations/cost_report
Headers: x-api-key, anthropic-version: 2023-06-01
Query: starting_at, ending_at (ISO 8601 UTC), bucket_width=1d, limit, group_by[]=description

Response (paginated):
{
  "data": [
    {
      "starting_at": "...",
      "ending_at": "...",
      "results": [
        {"currency": "USD", "amount": "1.234", "description": "...", "model": "claude-..."},
        ...
      ]
    }, ...
  ],
  "has_more": bool,
  "next_page": str | null
}
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

API_BASE = "https://api.anthropic.com"
API_VERSION = "2023-06-01"
ENV_KEY = "ANTHROPIC_ADMIN_API_KEY"


@dataclass
class CostBucket:
    starting_at: str
    ending_at: str
    amount_usd: float
    model: str
    description: str = ""


@dataclass
class CostReport:
    period_start: date
    period_end: date
    total_usd: float
    currency: str = "USD"
    by_model: dict[str, float] = field(default_factory=dict)
    buckets: list[CostBucket] = field(default_factory=list)
    fetched_at: str = ""
    raw_pages: int = 0


class AdminApiError(Exception):
    pass


def admin_key_present(env: Optional[dict] = None) -> bool:
    e = env if env is not None else os.environ
    return bool(e.get(ENV_KEY, "").strip())


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _http_get(url: str, headers: dict, timeout: float = 15.0) -> dict:
    req = Request(url, headers=headers, method="GET")
    try:
        with urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
        return json.loads(body)
    except HTTPError as e:
        try:
            err_body = e.read().decode("utf-8")
        except Exception:
            err_body = ""
        raise AdminApiError(f"HTTP {e.code}: {err_body[:300]}") from e
    except URLError as e:
        raise AdminApiError(f"network error: {e.reason}") from e
    except (TimeoutError, json.JSONDecodeError) as e:
        raise AdminApiError(f"{type(e).__name__}: {e}") from e


def fetch_cost_report(
    period_start: date,
    period_end: date,
    api_key: Optional[str] = None,
    bucket_width: str = "1d",
    limit: int = 31,
    base_url: str = API_BASE,
) -> CostReport:
    """Fetch the Anthropic cost report for [period_start, period_end] inclusive.

    Pages through `next_page` until exhausted.
    """
    key = api_key or os.environ.get(ENV_KEY, "").strip()
    if not key:
        raise AdminApiError(
            f"admin API key not set. Create one at console.anthropic.com and export {ENV_KEY}."
        )

    start_dt = datetime.combine(period_start, datetime.min.time(), tzinfo=timezone.utc)
    end_dt = datetime.combine(
        period_end + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc
    )

    headers = {
        "x-api-key": key,
        "anthropic-version": API_VERSION,
        "accept": "application/json",
    }

    base_params = {
        "starting_at": _iso(start_dt),
        "ending_at": _iso(end_dt),
        "bucket_width": bucket_width,
        "limit": str(limit),
    }
    base_params_pairs = list(base_params.items()) + [("group_by[]", "description")]

    next_page: Optional[str] = None
    pages = 0
    buckets: list[CostBucket] = []
    total = 0.0
    by_model: dict[str, float] = {}
    currency = "USD"

    while True:
        params = list(base_params_pairs)
        if next_page:
            params.append(("page", next_page))
        url = f"{base_url}/v1/organizations/cost_report?" + urlencode(params, doseq=True)
        body = _http_get(url, headers)
        pages += 1

        for bucket in body.get("data", []) or []:
            s_at = str(bucket.get("starting_at", ""))
            e_at = str(bucket.get("ending_at", ""))
            for row in bucket.get("results", []) or []:
                try:
                    amount = float(row.get("amount", 0) or 0)
                except (TypeError, ValueError):
                    amount = 0.0
                model = str(row.get("model") or row.get("description") or "unknown")
                cur = str(row.get("currency") or "USD")
                if cur:
                    currency = cur
                buckets.append(
                    CostBucket(
                        starting_at=s_at,
                        ending_at=e_at,
                        amount_usd=amount,
                        model=model,
                        description=str(row.get("description") or ""),
                    )
                )
                total += amount
                by_model[model] = by_model.get(model, 0.0) + amount

        if not body.get("has_more"):
            break
        next_page = body.get("next_page")
        if not next_page:
            break
        if pages > 100:
            break  # safety cap

    return CostReport(
        period_start=period_start,
        period_end=period_end,
        total_usd=total,
        currency=currency,
        by_model=by_model,
        buckets=buckets,
        fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        raw_pages=pages,
    )
