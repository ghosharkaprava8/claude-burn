"""Tests for analytics aggregation and transcript ingest."""
import shutil
from datetime import date
from pathlib import Path

from claude_burn import analytics, storage
from claude_burn.models import StoredSession

FIXTURE = Path(__file__).parent / "fixtures" / "sample.jsonl"


def _make(session_id: str, model: str, cost: float, tokens: int, last: str) -> StoredSession:
    return StoredSession(
        session_id=session_id,
        project="p",
        last_seen=last,
        model=model,
        input_tokens=tokens,
        output_tokens=0,
        cache_creation_tokens=0,
        cache_read_tokens=0,
        turn_count=1,
        cost_usd=cost,
        is_estimated=True,
        transcript_path="",
    )


def test_billing_period_basic():
    start, end = analytics.billing_period(reset_day=1, today=date(2026, 4, 19))
    assert start == date(2026, 4, 1)
    assert end == date(2026, 4, 30)


def test_aggregate_model_breakdown_sums_and_pct():
    sessions = [
        _make("a", "claude-sonnet-4-6", 6.0, 600, "2026-04-10T00:00:00+00:00"),
        _make("b", "claude-haiku-4-5", 4.0, 400, "2026-04-11T00:00:00+00:00"),
    ]
    a = analytics.aggregate(sessions)
    assert a.total_cost_usd == 10.0
    assert a.session_count == 2
    labels = {m.model for m in a.by_model}
    assert labels == {"sonnet", "haiku"}
    sonnet = next(m for m in a.by_model if m.model == "sonnet")
    assert sonnet.cost_pct == 60.0


def test_aggregate_empty_sessions():
    a = analytics.aggregate([])
    assert a.total_cost_usd == 0.0
    assert a.session_count == 0
    assert a.by_model == []


def test_dominant_model():
    sessions = [
        _make("a", "claude-sonnet-4-6", 6.0, 600, "2026-04-10T00:00:00+00:00"),
        _make("b", "claude-haiku-4-5", 4.0, 400, "2026-04-11T00:00:00+00:00"),
    ]
    a = analytics.aggregate(sessions)
    dom = analytics.dominant_model(a)
    assert dom is not None
    assert dom.model == "sonnet"


def test_import_session_from_transcript_writes_to_db(tmp_path: Path):
    db = tmp_path / "h.db"
    fixture_copy = tmp_path / "test-session-001.jsonl"
    shutil.copy(FIXTURE, fixture_copy)
    s = analytics.import_session_from_transcript(fixture_copy, db=db)
    assert s is not None
    assert s.session_id == "test-session-001"
    assert s.is_estimated is True
    assert s.cost_usd > 0
    got = storage.get_session("test-session-001", path=db)
    assert got is not None
    assert got.cost_usd == s.cost_usd


def test_backfill_history(tmp_path: Path):
    db = tmp_path / "h.db"
    td = tmp_path / "transcripts"
    td.mkdir()
    shutil.copy(FIXTURE, td / "session-1.jsonl")
    shutil.copy(FIXTURE, td / "session-2.jsonl")
    n = analytics.backfill_history(transcripts_dir=td, db=db)
    assert n == 2
    assert len(storage.all_sessions(path=db)) == 2
