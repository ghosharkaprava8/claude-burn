"""Analytics: rollups across stored sessions."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Optional

from claude_burn.models import ModelBreakdown, PeriodAnalytics, StoredSession
from claude_burn.pricing import normalize_model
from claude_burn import storage
from claude_burn.sources.transcripts import (
    default_transcripts_dir,
    find_transcripts,
    project_name_from_path,
)
from claude_burn.parser import parse_transcript
from claude_burn.pricing import calc_cost


def billing_period(reset_day: int = 1, today: Optional[date] = None) -> tuple[date, date]:
    if today is None:
        today = date.today()
    reset_day = max(1, min(reset_day, 28))
    if today.day >= reset_day:
        start = date(today.year, today.month, reset_day)
    else:
        if today.month == 1:
            start = date(today.year - 1, 12, reset_day)
        else:
            start = date(today.year, today.month - 1, reset_day)
    if start.month == 12:
        next_reset = date(start.year + 1, 1, reset_day)
    else:
        next_reset = date(start.year, start.month + 1, reset_day)
    return (start, next_reset - timedelta(days=1))


def _model_label(model: str) -> str:
    """Compact label: 'sonnet', 'opus', 'haiku', or normalized model id."""
    n = normalize_model(model)
    if "sonnet" in n:
        return "sonnet"
    if "opus" in n:
        return "opus"
    if "haiku" in n:
        return "haiku"
    if n == "mixed":
        return "mixed"
    return n


def aggregate(sessions: Iterable[StoredSession]) -> PeriodAnalytics:
    """Aggregate already-restricted-to-period sessions into PeriodAnalytics."""
    sessions = list(sessions)
    total_cost = sum(s.cost_usd for s in sessions)
    total_tokens = sum(s.total_tokens for s in sessions)
    is_estimated = True  # transcript-derived costs are always estimated; billed override flips this

    by_cost: dict[str, float] = defaultdict(float)
    by_tokens: dict[str, int] = defaultdict(int)
    for s in sessions:
        label = _model_label(s.model)
        by_cost[label] += s.cost_usd
        by_tokens[label] += s.total_tokens

    breakdown: list[ModelBreakdown] = []
    for model in sorted(by_cost.keys(), key=lambda m: by_cost[m], reverse=True):
        c = by_cost[model]
        t = by_tokens[model]
        breakdown.append(
            ModelBreakdown(
                model=model,
                cost_usd=c,
                tokens=t,
                cost_pct=(c / total_cost * 100.0) if total_cost > 0 else 0.0,
                token_pct=(t / total_tokens * 100.0) if total_tokens > 0 else 0.0,
            )
        )

    today = date.today()
    return PeriodAnalytics(
        period_start=today.replace(day=1),
        period_end=today,
        total_cost_usd=total_cost,
        total_tokens=total_tokens,
        session_count=len(sessions),
        is_estimated=is_estimated,
        by_model=breakdown,
        total_input_tokens=sum(s.input_tokens for s in sessions),
        total_output_tokens=sum(s.output_tokens for s in sessions),
        total_cache_creation_tokens=sum(s.cache_creation_tokens for s in sessions),
        total_cache_read_tokens=sum(s.cache_read_tokens for s in sessions),
        total_turns=sum(s.turn_count for s in sessions),
    )


def period_analytics(
    reset_day: int = 1,
    db: Optional[Path] = None,
    today: Optional[date] = None,
    auto_resync: bool = True,
) -> PeriodAnalytics:
    start, end = billing_period(reset_day=reset_day, today=today)
    iso_start = datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc).isoformat(timespec="seconds")
    sessions = storage.sessions_since(iso_start, path=db)
    agg = aggregate(sessions)
    agg.period_start = start
    agg.period_end = end

    if auto_resync:
        _maybe_auto_resync_billed(start, end, db=db)
    billed = _load_billed(start, end, db=db)
    if billed is not None:
        agg.total_cost_usd = billed["total_usd"]
        agg.is_estimated = False
        by_model_billed = billed.get("by_model") or {}
        if by_model_billed:
            total = float(billed["total_usd"]) or 0.0
            existing_tokens = {m.model: m.tokens for m in agg.by_model}
            new_breakdown: list[ModelBreakdown] = []
            tok_total = sum(existing_tokens.values()) or 1
            for raw_model, cost in sorted(by_model_billed.items(), key=lambda kv: -kv[1]):
                label = _model_label(raw_model)
                tokens = existing_tokens.get(label, 0)
                new_breakdown.append(
                    ModelBreakdown(
                        model=label,
                        cost_usd=float(cost),
                        tokens=tokens,
                        cost_pct=(float(cost) / total * 100.0) if total else 0.0,
                        token_pct=(tokens / tok_total * 100.0) if tok_total else 0.0,
                    )
                )
            agg.by_model = new_breakdown
    return agg


def _maybe_auto_resync_billed(start: date, end: date, db: Optional[Path] = None) -> None:
    """If admin key available AND billed cache stale (>6h or wrong period), refresh silently."""
    from claude_burn.config import load_admin_api_key, load_cache_settings
    key = load_admin_api_key()
    if not key:
        return
    ttl_hours = load_cache_settings()["billed_hours"]
    raw = storage.get_meta("billed_report", path=db)
    needs_sync = True
    if raw:
        try:
            import json as _json
            data = _json.loads(raw)
            ps = date.fromisoformat(data["period_start"])
            pe = date.fromisoformat(data["period_end"])
            fetched = data.get("fetched_at", "")
            if ps == start and pe == end and fetched:
                fetched_dt = datetime.fromisoformat(fetched.replace("Z", "+00:00"))
                age = (datetime.now(timezone.utc) - fetched_dt).total_seconds()
                if age < ttl_hours * 3600:
                    needs_sync = False
        except Exception:
            pass
    if not needs_sync:
        return
    # Silent background-style sync; never raise.
    try:
        from claude_burn.sources.console_api import fetch_cost_report
        report = fetch_cost_report(start, end, api_key=key)
        import json as _json
        payload = {
            "period_start": report.period_start.isoformat(),
            "period_end": report.period_end.isoformat(),
            "total_usd": report.total_usd,
            "currency": report.currency,
            "by_model": report.by_model,
            "fetched_at": report.fetched_at,
            "pages": report.raw_pages,
        }
        storage.set_meta("billed_report", _json.dumps(payload), path=db)
    except Exception:
        pass


def _load_billed(start: date, end: date, db: Optional[Path] = None) -> Optional[dict]:
    raw = storage.get_meta("billed_report", path=db)
    if not raw:
        return None
    try:
        import json as _json
        data = _json.loads(raw)
    except Exception:
        return None
    try:
        ps = date.fromisoformat(data["period_start"])
        pe = date.fromisoformat(data["period_end"])
    except Exception:
        return None
    if ps != start or pe != end:
        return None
    return data


def dominant_model(analytics: PeriodAnalytics) -> Optional[ModelBreakdown]:
    if not analytics.by_model:
        return None
    return analytics.by_model[0]


_PROMPT_SKIP_PREFIXES = (
    "<command-",
    "<local-command",
    "<system-reminder",
    "<task-notification",
    "<bash-",
    "<user-prompt",
    "[Request interrupted",
    "[file:",
    "Caveat:",
    "You are working in this repo:",
    "Base directory for this skill:",
    "The user opened the file",
    "Tool result",
    "tool_use_id",
)


def _strip_to_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                t = str(block.get("text") or "")
                if t:
                    return t
    return ""


def extract_prompts(
    transcript_path: Path,
    max_chars: int = 200,
) -> list:
    """Walk a JSONL transcript and emit one PromptRow per real user prompt.

    Each row groups: the user prompt + tokens of all subsequent assistant turns
    until the next user prompt. Skips Claude Code injected metadata.
    """
    from claude_burn.models import PromptRow
    import json as _json

    rows: list = []
    project = project_name_from_path(transcript_path)
    session_id = transcript_path.stem

    current: Optional[PromptRow] = None

    try:
        f = open(transcript_path, "r", encoding="utf-8", errors="replace")
    except OSError:
        return rows

    with f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = _json.loads(line)
            except _json.JSONDecodeError:
                continue
            etype = entry.get("type")
            ts = str(entry.get("timestamp") or "")

            if etype == "user":
                msg = entry.get("message") or {}
                text = _strip_to_text(msg.get("content")).strip()
                if not text:
                    continue
                if any(text.startswith(p) for p in _PROMPT_SKIP_PREFIXES):
                    continue
                if text.startswith("/"):
                    text = text.splitlines()[0].strip()
                text = " ".join(text.split())
                if len(text) < 4:
                    continue
                # Emit previous row if it had any model response
                if current is not None and (current.input_tokens or current.output_tokens or
                                            current.cache_creation_tokens):
                    rows.append(current)
                short = text if len(text) <= max_chars else text[: max_chars - 1] + "…"
                current = PromptRow(
                    timestamp=ts,
                    project=project,
                    session_id=session_id,
                    model="",
                    user_text=short,
                    transcript_path=str(transcript_path),
                )
                continue

            if etype != "assistant":
                continue
            if entry.get("isSidechain", False) is True:
                continue
            usage = entry.get("message", {}).get("usage", {}) or {}
            if usage.get("output_tokens", 0) == 0:
                continue
            model = entry.get("message", {}).get("model", "") or ""
            if model == "<synthetic>":
                continue
            if current is None:
                continue
            current.input_tokens += int(usage.get("input_tokens", 0) or 0)
            current.output_tokens += int(usage.get("output_tokens", 0) or 0)
            current.cache_creation_tokens += int(usage.get("cache_creation_input_tokens", 0) or 0)
            current.cache_read_tokens += int(usage.get("cache_read_input_tokens", 0) or 0)
            current.model = model

    if current is not None and (current.input_tokens or current.output_tokens or
                                current.cache_creation_tokens):
        rows.append(current)

    # Cost per row
    for r in rows:
        cost = calc_cost(
            r.input_tokens, r.output_tokens, r.cache_creation_tokens, r.cache_read_tokens,
            r.model or "claude-sonnet-4-6",
        )
        r.cost_usd = cost.cost_usd
    return rows


def recent_prompts(
    transcripts_dir: Optional[Path] = None,
    limit: int = 10,
) -> list:
    """Walk transcripts newest first; return up to `limit` PromptRows globally."""
    from claude_burn.sources.transcripts import find_transcripts as _find
    base = transcripts_dir or default_transcripts_dir()
    files = _find(base)
    files.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0.0, reverse=True)
    out: list = []
    for f in files:
        try:
            rows = extract_prompts(f)
        except Exception:
            continue
        # rows are file-order (oldest first); reverse so newest first
        rows.reverse()
        for r in rows:
            out.append(r)
            if len(out) >= limit:
                return out
    return out


def _extract_first_prompt(transcript_path: Path, max_chars: int = 200) -> str:
    """Find the first substantive human prompt in a JSONL transcript.

    Skips Claude Code injected metadata (slash command headers, skill intros,
    system reminders, tool results) until finding a real user message.
    """
    import json as _json
    try:
        with open(transcript_path, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = _json.loads(line)
                except _json.JSONDecodeError:
                    continue
                if entry.get("type") != "user":
                    continue
                msg = entry.get("message") or {}
                text = _strip_to_text(msg.get("content")).strip()
                if not text:
                    continue
                if any(text.startswith(p) for p in _PROMPT_SKIP_PREFIXES):
                    continue
                # Slash command invocation — pull out the command name + args
                if text.startswith("/"):
                    first_line = text.splitlines()[0].strip()
                    text = first_line
                text = " ".join(text.split())
                if len(text) < 4:
                    continue
                if len(text) > max_chars:
                    text = text[: max_chars - 1] + "…"
                return text
    except OSError:
        pass
    return ""


def import_session_from_transcript(
    transcript_path: Path,
    db: Optional[Path] = None,
) -> Optional[StoredSession]:
    """Parse a JSONL transcript and upsert into history. Returns the stored session."""
    stats = parse_transcript(str(transcript_path))
    if stats is None:
        return None
    cost_model = stats.model if stats.model != "mixed" else "claude-sonnet-4-6"
    cost = calc_cost(
        stats.input_tokens,
        stats.output_tokens,
        stats.cache_creation_tokens,
        stats.cache_read_tokens,
        cost_model,
    )
    try:
        last_seen = datetime.fromtimestamp(
            transcript_path.stat().st_mtime, tz=timezone.utc
        ).isoformat(timespec="seconds")
    except OSError:
        last_seen = storage.now_iso()

    lt = stats.last_turn
    s = StoredSession(
        session_id=stats.session_id,
        project=project_name_from_path(transcript_path),
        last_seen=last_seen,
        model=stats.model,
        input_tokens=stats.input_tokens,
        output_tokens=stats.output_tokens,
        cache_creation_tokens=stats.cache_creation_tokens,
        cache_read_tokens=stats.cache_read_tokens,
        turn_count=stats.turn_count,
        cost_usd=cost.cost_usd,
        is_estimated=True,  # always estimated — local data has no billed cost
        transcript_path=str(transcript_path),
        last_turn_input_tokens=lt.input_tokens if lt else 0,
        last_turn_output_tokens=lt.output_tokens if lt else 0,
        last_turn_cache_creation_tokens=lt.cache_creation_tokens if lt else 0,
        last_turn_cache_read_tokens=lt.cache_read_tokens if lt else 0,
        last_turn_model=lt.model if lt else "",
        summary=_extract_first_prompt(transcript_path),
    )
    storage.upsert_session(s, path=db)
    return s


def backfill_history(
    transcripts_dir: Optional[Path] = None,
    db: Optional[Path] = None,
) -> int:
    """Walk all transcripts and upsert into history. Returns number of sessions imported."""
    base = transcripts_dir or default_transcripts_dir()
    files = find_transcripts(base)
    count = 0
    for f in files:
        try:
            if import_session_from_transcript(f, db=db) is not None:
                count += 1
        except Exception:
            continue
    return count
