"""Tests for Claude Code settings.json Stop hook integration."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from claude_burn.claude_settings import (
    EVENT,
    HOOK_COMMAND,
    is_registered,
    register_stop_hook,
)


def _read(p: Path) -> dict:
    return json.loads(p.read_text())


def test_creates_settings_when_missing(tmp_path: Path):
    p = tmp_path / "settings.json"
    status, bak = register_stop_hook(p)
    assert status == "created"
    assert bak is None
    data = _read(p)
    assert is_registered(data)
    assert data["hooks"][EVENT][0]["hooks"][0]["command"] == HOOK_COMMAND


def test_adds_to_existing_settings_without_stop(tmp_path: Path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}}))
    status, bak = register_stop_hook(p)
    assert status == "added"
    assert bak is not None and bak.exists()
    data = _read(p)
    assert is_registered(data)
    assert "SessionStart" in data["hooks"]


def test_idempotent_when_already_registered(tmp_path: Path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({
        "hooks": {EVENT: [{"hooks": [{"type": "command", "command": HOOK_COMMAND}]}]}
    }))
    status, bak = register_stop_hook(p)
    assert status == "exists"
    assert bak is None


def test_does_not_duplicate_with_extra_args(tmp_path: Path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({
        "hooks": {EVENT: [{"hooks": [{"type": "command", "command": HOOK_COMMAND + " --quiet"}]}]}
    }))
    status, _ = register_stop_hook(p)
    assert status == "exists"


def test_creates_parent_dir(tmp_path: Path):
    p = tmp_path / "nested" / "dir" / "settings.json"
    status, _ = register_stop_hook(p)
    assert status == "created"
    assert p.exists()


def test_invalid_json_raises(tmp_path: Path):
    p = tmp_path / "settings.json"
    p.write_text("not json {{{")
    with pytest.raises(RuntimeError):
        register_stop_hook(p)


def test_non_object_root_raises(tmp_path: Path):
    p = tmp_path / "settings.json"
    p.write_text("[]")
    with pytest.raises(RuntimeError):
        register_stop_hook(p)
