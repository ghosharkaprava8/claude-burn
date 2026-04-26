"""Tests for the click CLI."""
import json
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from claude_burn.cli import cli


FIXTURE = Path(__file__).parent / "fixtures" / "sample.jsonl"


@pytest.fixture
def isolated(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("CLAUDE_BURN_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setenv("CLAUDE_BURN_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


def test_help(isolated):
    r = CliRunner().invoke(cli, ["--help"])
    assert r.exit_code == 0
    assert "claude-burn" in r.output


def test_version(isolated):
    r = CliRunner().invoke(cli, ["--version"])
    assert r.exit_code == 0


def test_init_no_backfill(isolated):
    r = CliRunner().invoke(cli, ["init", "--no-backfill"])
    assert r.exit_code == 0
    assert "config" in r.output


def test_doctor_runs_with_json(isolated):
    r = CliRunner().invoke(cli, ["init", "--no-backfill"])
    assert r.exit_code == 0
    r = CliRunner().invoke(cli, ["doctor", "--json"])
    assert r.exit_code == 0
    data = json.loads(r.output)
    assert "config_path" in data
    assert "billed_cost_available" in data
    assert data["billed_cost_available"] is False
    assert data["admin_api_key_set"] is False


def test_status_compact_with_no_data(isolated):
    CliRunner().invoke(cli, ["init", "--no-backfill"])
    r = CliRunner().invoke(cli, ["status"])
    assert r.exit_code == 0
    assert r.output.count("\n") <= 2  # one trailing newline allowed


def test_status_after_import(isolated, tmp_path: Path):
    td = tmp_path / "transcripts"
    td.mkdir()
    shutil.copy(FIXTURE, td / "imported-session.jsonl")
    cfg = isolated / "cfg" / "config.toml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(
        f'[budget]\nmonthly_usd = 50.0\nreset_day = 1\n[sources]\ntranscripts_dir = "{td}"\n'
    )
    r = CliRunner().invoke(cli, ["init"])
    assert r.exit_code == 0
    r = CliRunner().invoke(cli, ["status"])
    assert r.exit_code == 0
    assert "$" in r.output
    assert "[" in r.output and "]" in r.output  # progress bar


def test_last_no_data(isolated):
    CliRunner().invoke(cli, ["init", "--no-backfill"])
    r = CliRunner().invoke(cli, ["last"])
    assert r.exit_code == 0
    assert "no task" in r.output


def test_detail_runs(isolated):
    CliRunner().invoke(cli, ["init", "--no-backfill"])
    r = CliRunner().invoke(cli, ["detail"])
    assert r.exit_code == 0
    assert "billing period" in r.output


def test_budgets_set_and_clear(isolated):
    CliRunner().invoke(cli, ["init", "--no-backfill"])
    r = CliRunner().invoke(cli, ["budgets", "--monthly", "100", "--reset-day", "15"])
    assert r.exit_code == 0
    assert "$100" in r.output
    r = CliRunner().invoke(cli, ["budgets", "--clear"])
    assert r.exit_code == 0
    assert "not configured" in r.output


def test_status_json(isolated, tmp_path: Path):
    td = tmp_path / "transcripts"
    td.mkdir()
    shutil.copy(FIXTURE, td / "x.jsonl")
    cfg = isolated / "cfg" / "config.toml"
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(f'[budget]\nmonthly_usd = 50.0\n[sources]\ntranscripts_dir = "{td}"\n')
    CliRunner().invoke(cli, ["init"])
    r = CliRunner().invoke(cli, ["status", "--json"])
    assert r.exit_code == 0
    data = json.loads(r.output)
    assert data["estimated"] is True
    assert "by_model" in data
