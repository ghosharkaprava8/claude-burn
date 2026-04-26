"""Tests for config + paths."""
import os
from pathlib import Path

from claude_burn import config


def _isolate(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CLAUDE_BURN_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("CLAUDE_BURN_DATA_DIR", str(tmp_path / "data"))


def test_paths_respect_env(tmp_path: Path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    assert config.config_dir() == tmp_path / "cfg"
    assert config.data_dir() == tmp_path / "data"
    assert config.config_path() == tmp_path / "cfg" / "config.toml"


def test_write_default_config_creates(tmp_path: Path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    p, created = config.write_default_config()
    assert created is True
    assert p.exists()
    again, created2 = config.write_default_config()
    assert created2 is False


def test_load_budget_default_when_no_config(tmp_path: Path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    b = config.load_budget()
    assert b.monthly_usd is None
    assert b.reset_day == 1


def test_load_budget_reads_values(tmp_path: Path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    config.ensure_dirs()
    config.config_path().write_text(
        "[budget]\nmonthly_usd = 75.0\nreset_day = 15\n"
    )
    b = config.load_budget()
    assert b.monthly_usd == 75.0
    assert b.reset_day == 15


def test_load_transcripts_dir_default(tmp_path: Path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    p = config.load_transcripts_dir()
    assert p.name == "projects"


def test_load_transcripts_dir_override(tmp_path: Path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    config.ensure_dirs()
    config.config_path().write_text(
        f'[sources]\ntranscripts_dir = "{tmp_path}"\n'
    )
    assert config.load_transcripts_dir() == tmp_path


def test_load_display_defaults(tmp_path: Path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    d = config.load_display()
    assert d["max_width"] == 120
    assert d["show_model_share"] is True


def test_reset_day_clamped(tmp_path: Path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    config.ensure_dirs()
    config.config_path().write_text("[budget]\nreset_day = 31\n")
    assert config.load_budget().reset_day == 28
