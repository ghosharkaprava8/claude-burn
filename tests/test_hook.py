"""Tests for the Stop hook handler."""
import io
import json
import shutil
import sys
from pathlib import Path

import pytest

from claude_burn import hook as hook_module


FIXTURE = Path(__file__).parent / "fixtures" / "sample.jsonl"


def _isolate(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CLAUDE_BURN_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("CLAUDE_BURN_DATA_DIR", str(tmp_path / "data"))


def test_hook_empty_stdin_returns_zero(tmp_path: Path, monkeypatch, capsys):
    _isolate(tmp_path, monkeypatch)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    rc = hook_module.run()
    assert rc == 0
    captured = capsys.readouterr()
    assert captured.out == ""  # stdout must stay empty
    assert "[claude-burn]" in captured.err


def test_hook_with_transcript_path_writes_history(tmp_path: Path, monkeypatch, capsys):
    _isolate(tmp_path, monkeypatch)
    transcript = tmp_path / "session-001.jsonl"
    shutil.copy(FIXTURE, transcript)
    payload = json.dumps({"session_id": "session-001", "transcript_path": str(transcript)})
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    rc = hook_module.run()
    assert rc == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "[claude-burn]" in captured.err
    assert "tok" in captured.err

    from claude_burn import storage
    s = storage.get_session("session-001")
    assert s is not None
    assert s.cost_usd > 0


def test_hook_garbage_stdin_does_not_raise(tmp_path: Path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    monkeypatch.setattr("sys.stdin", io.StringIO("not valid json {{{"))
    rc = hook_module.run()
    assert rc == 0


def test_hook_missing_transcript_falls_back(tmp_path: Path, monkeypatch, capsys):
    _isolate(tmp_path, monkeypatch)
    payload = json.dumps({"session_id": "missing", "transcript_path": "/nope/x.jsonl"})
    monkeypatch.setattr("sys.stdin", io.StringIO(payload))
    rc = hook_module.run()
    assert rc == 0
    captured = capsys.readouterr()
    assert captured.out == ""
