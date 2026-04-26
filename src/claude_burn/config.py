"""TOML config + XDG-style paths for claude-burn."""
from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Optional

from claude_burn.models import BudgetConfig


def _xdg_config_home() -> Path:
    env = os.environ.get("XDG_CONFIG_HOME")
    if env:
        return Path(env)
    return Path.home() / ".config"


def _xdg_data_home() -> Path:
    env = os.environ.get("XDG_DATA_HOME")
    if env:
        return Path(env)
    return Path.home() / ".local" / "share"


def config_dir() -> Path:
    override = os.environ.get("CLAUDE_BURN_CONFIG_DIR")
    if override:
        return Path(override)
    return _xdg_config_home() / "claude-burn"


def data_dir() -> Path:
    override = os.environ.get("CLAUDE_BURN_DATA_DIR")
    if override:
        return Path(override)
    return _xdg_data_home() / "claude-burn"


def config_path() -> Path:
    return config_dir() / "config.toml"


def db_path() -> Path:
    return data_dir() / "history.db"


DEFAULT_CONFIG_TOML = """\
# claude-burn configuration

[budget]
# Monthly budget in USD. Uncomment to enable budget tracking.
# monthly_usd = 50.0

# Day of month your budget resets (1-28).
reset_day = 1

[display]
# Maximum width for the compact status line.
max_width = 120

# Show model share when it fits on the compact line.
show_model_share = true

[sources]
# Path to Claude Code transcripts directory.
# transcripts_dir = "~/.claude/projects"
"""


def ensure_dirs() -> None:
    config_dir().mkdir(parents=True, exist_ok=True)
    data_dir().mkdir(parents=True, exist_ok=True)


def write_default_config(force: bool = False) -> tuple[Path, bool]:
    """Write a default config.toml. Returns (path, created)."""
    ensure_dirs()
    p = config_path()
    if p.exists() and not force:
        return p, False
    p.write_text(DEFAULT_CONFIG_TOML)
    return p, True


def load_raw() -> dict:
    p = config_path()
    try:
        with open(p, "rb") as f:
            return tomllib.load(f)
    except (FileNotFoundError, OSError, tomllib.TOMLDecodeError):
        return {}


def load_budget() -> BudgetConfig:
    raw = load_raw()
    b = raw.get("budget", {}) if isinstance(raw, dict) else {}
    monthly = b.get("monthly_usd")
    if monthly is not None:
        try:
            monthly = float(monthly)
        except (TypeError, ValueError):
            monthly = None
    try:
        reset_day = int(b.get("reset_day", 1))
    except (TypeError, ValueError):
        reset_day = 1
    return BudgetConfig(
        monthly_usd=monthly,
        reset_day=max(1, min(reset_day, 28)),
    )


def load_transcripts_dir() -> Path:
    raw = load_raw()
    src = raw.get("sources", {}) if isinstance(raw, dict) else {}
    s = src.get("transcripts_dir", "")
    if s:
        return Path(s).expanduser()
    return Path.home() / ".claude" / "projects"


def load_display() -> dict:
    raw = load_raw()
    d = raw.get("display", {}) if isinstance(raw, dict) else {}
    return {
        "max_width": int(d.get("max_width", 120)),
        "show_model_share": bool(d.get("show_model_share", True)),
    }


def load_admin_api_key() -> Optional[str]:
    """Read admin API key from env var (preferred) or config file."""
    env = os.environ.get("ANTHROPIC_ADMIN_API_KEY", "").strip()
    if env:
        return env
    raw = load_raw()
    a = raw.get("anthropic", {}) if isinstance(raw, dict) else {}
    key = a.get("admin_api_key", "") if isinstance(a, dict) else ""
    return key.strip() if isinstance(key, str) and key.strip() else None


def save_admin_api_key(key: str) -> Path:
    """Persist admin API key to config.toml [anthropic] section, chmod 0600."""
    ensure_dirs()
    p = config_path()
    text = p.read_text() if p.exists() else DEFAULT_CONFIG_TOML
    if "[anthropic]" in text:
        # Replace existing key line
        lines = text.splitlines()
        in_section = False
        replaced = False
        for i, line in enumerate(lines):
            stripped = line.strip()
            if stripped == "[anthropic]":
                in_section = True
                continue
            if stripped.startswith("[") and stripped.endswith("]"):
                in_section = False
                continue
            if in_section and (stripped.startswith("admin_api_key") or
                               stripped.startswith("# admin_api_key")):
                lines[i] = f'admin_api_key = "{key}"'
                replaced = True
                break
        if not replaced:
            # Append after [anthropic] header
            for i, line in enumerate(lines):
                if line.strip() == "[anthropic]":
                    lines.insert(i + 1, f'admin_api_key = "{key}"')
                    break
        text = "\n".join(lines) + ("\n" if not text.endswith("\n") else "")
    else:
        text = text.rstrip() + f'\n\n[anthropic]\nadmin_api_key = "{key}"\n'
    p.write_text(text)
    try:
        p.chmod(0o600)
    except OSError:
        pass
    return p


def load_cache_settings() -> dict:
    raw = load_raw()
    c = raw.get("cache", {}) if isinstance(raw, dict) else {}
    return {
        "billed_hours": int(c.get("billed_hours", 6)),
    }
