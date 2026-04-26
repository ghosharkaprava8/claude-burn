"""Discovery helpers for Claude Code JSONL transcripts."""
from __future__ import annotations

from pathlib import Path
from typing import Iterable, Optional


def default_transcripts_dir() -> Path:
    return Path.home() / ".claude" / "projects"


def find_transcripts(
    base_dir: Optional[Path] = None,
) -> list[Path]:
    """Return all .jsonl files under base_dir, sorted oldest-mtime first."""
    base = base_dir or default_transcripts_dir()
    if not base.exists():
        return []
    files = list(base.rglob("*.jsonl"))
    files.sort(key=lambda p: _safe_mtime(p))
    return files


def find_transcript_for_session(
    session_id: str,
    base_dir: Optional[Path] = None,
) -> Optional[Path]:
    base = base_dir or default_transcripts_dir()
    if not base.exists() or not session_id:
        return None
    candidates = list(base.rglob(f"{session_id}.jsonl"))
    if not candidates:
        return None
    candidates.sort(key=lambda p: _safe_mtime(p), reverse=True)
    return candidates[0]


def latest_transcript(base_dir: Optional[Path] = None) -> Optional[Path]:
    files = find_transcripts(base_dir)
    if not files:
        return None
    return max(files, key=_safe_mtime)


def _safe_mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def project_name_from_path(path: Path) -> str:
    """Claude Code stores transcripts in ~/.claude/projects/<sanitized>/<id>.jsonl.
    Return the sanitized parent directory name as project label."""
    try:
        return path.parent.name
    except Exception:
        return ""
