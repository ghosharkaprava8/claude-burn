"""Tests for SQLite storage."""
from pathlib import Path

from claude_burn.models import StoredSession
from claude_burn import storage


def _make(session_id: str = "s1", model: str = "claude-sonnet-4-6", cost: float = 1.23, last: str = "2026-04-20T10:00:00+00:00") -> StoredSession:
    return StoredSession(
        session_id=session_id,
        project="proj",
        last_seen=last,
        model=model,
        input_tokens=100,
        output_tokens=200,
        cache_creation_tokens=50,
        cache_read_tokens=10,
        turn_count=3,
        cost_usd=cost,
        is_estimated=True,
        transcript_path="/tmp/x.jsonl",
    )


def test_init_db_creates_schema(tmp_path: Path):
    db = tmp_path / "h.db"
    storage.init_db(db)
    assert db.exists()


def test_upsert_and_get(tmp_path: Path):
    db = tmp_path / "h.db"
    s = _make()
    storage.upsert_session(s, path=db)
    got = storage.get_session("s1", path=db)
    assert got is not None
    assert got.session_id == "s1"
    assert got.cost_usd == 1.23
    assert got.is_estimated is True


def test_upsert_replaces(tmp_path: Path):
    db = tmp_path / "h.db"
    storage.upsert_session(_make(cost=1.0), path=db)
    storage.upsert_session(_make(cost=2.5), path=db)
    got = storage.get_session("s1", path=db)
    assert got is not None
    assert got.cost_usd == 2.5


def test_latest_session_orders_by_last_seen(tmp_path: Path):
    db = tmp_path / "h.db"
    storage.upsert_session(_make(session_id="old", last="2026-04-01T00:00:00+00:00"), path=db)
    storage.upsert_session(_make(session_id="new", last="2026-04-20T00:00:00+00:00"), path=db)
    latest = storage.latest_session(path=db)
    assert latest is not None
    assert latest.session_id == "new"


def test_sessions_since_filters(tmp_path: Path):
    db = tmp_path / "h.db"
    storage.upsert_session(_make(session_id="old", last="2026-03-01T00:00:00+00:00"), path=db)
    storage.upsert_session(_make(session_id="new", last="2026-04-15T00:00:00+00:00"), path=db)
    sessions = storage.sessions_since("2026-04-01T00:00:00+00:00", path=db)
    ids = {s.session_id for s in sessions}
    assert ids == {"new"}
