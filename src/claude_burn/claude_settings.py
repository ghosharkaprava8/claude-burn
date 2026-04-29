"""Claude Code settings.json integration for the claude-burn Stop hook."""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Optional, Tuple

HOOK_COMMAND = "claude-burn hook"
EVENT = "Stop"


def settings_path() -> Path:
    return Path.home() / ".claude" / "settings.json"


def _entry_has_hook(entry: dict) -> bool:
    for h in entry.get("hooks", []) or []:
        cmd = (h.get("command") or "").strip()
        if cmd == HOOK_COMMAND or cmd.startswith(HOOK_COMMAND + " "):
            return True
    return False


def is_registered(data: dict) -> bool:
    hooks = (data.get("hooks") or {}).get(EVENT) or []
    return any(_entry_has_hook(e) for e in hooks)


def _backup(path: Path) -> Path:
    suffix = time.strftime(".bak.%Y%m%d%H%M%S")
    bak = path.with_suffix(path.suffix + suffix)
    shutil.copy2(path, bak)
    return bak


def register_stop_hook(path: Optional[Path] = None) -> Tuple[str, Optional[Path]]:
    """Idempotently add the claude-burn Stop hook to Claude Code settings.

    Returns (status, backup_path). Status is one of:
      - "added": hook entry inserted
      - "exists": already present, no change
      - "created": settings.json did not exist, created with hook
    """
    p = path or settings_path()
    p.parent.mkdir(parents=True, exist_ok=True)

    if not p.exists():
        data = {"hooks": {EVENT: [{"hooks": [{"type": "command", "command": HOOK_COMMAND}]}]}}
        p.write_text(json.dumps(data, indent=2) + "\n")
        return "created", None

    raw = p.read_text() or "{}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise RuntimeError(f"could not parse {p}: {e}") from e
    if not isinstance(data, dict):
        raise RuntimeError(f"{p} is not a JSON object")

    if is_registered(data):
        return "exists", None

    bak = _backup(p)
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise RuntimeError(f"{p}: 'hooks' is not an object")
    stop = hooks.setdefault(EVENT, [])
    if not isinstance(stop, list):
        raise RuntimeError(f"{p}: 'hooks.{EVENT}' is not a list")
    stop.append({"hooks": [{"type": "command", "command": HOOK_COMMAND}]})
    p.write_text(json.dumps(data, indent=2) + "\n")
    return "added", bak
