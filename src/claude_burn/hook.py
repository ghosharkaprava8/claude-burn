"""Claude Code Stop-hook handler. Stdlib-only hot path.

Stdin payload (Stop event from Claude Code):
  {"session_id": "...", "transcript_path": "...", ...}

Behavior:
- Stdout: empty (Claude Code may parse stdout as JSON hook response).
- Stderr: one or two short lines summarizing usage.
- Never raise; always exit 0.
- Updates SQLite history when a transcript is found.
"""
from __future__ import annotations

import json
import signal
import sys
from pathlib import Path

HOOK_TIMEOUT_SECONDS = 8


def _emit(msg: str) -> None:
    try:
        sys.stderr.write(msg.rstrip() + "\n")
        sys.stderr.flush()
    except Exception:
        pass


def _read_payload() -> dict:
    try:
        data = sys.stdin.read()
    except Exception:
        return {}
    if not data:
        return {}
    try:
        obj = json.loads(data)
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _alarm_handler(signum, frame):  # type: ignore[no-untyped-def]
    raise TimeoutError("hook exceeded budget")


def run() -> int:
    # Hard time budget so the hook can never block Claude Code.
    try:
        signal.signal(signal.SIGALRM, _alarm_handler)
        signal.alarm(HOOK_TIMEOUT_SECONDS)
    except (ValueError, AttributeError):
        pass

    try:
        payload = _read_payload()
        session_id = str(payload.get("session_id") or "").strip()
        transcript_path = str(payload.get("transcript_path") or "").strip()

        # Lazy import to keep import cost out of the hook hot path failure mode.
        from claude_burn.config import load_budget, load_display, load_transcripts_dir
        from claude_burn.analytics import import_session_from_transcript, period_analytics
        from claude_burn.storage import latest_session
        from claude_burn.display import compact_status
        from claude_burn.sources.transcripts import find_transcript_for_session

        path: Path | None = None
        if transcript_path:
            p = Path(transcript_path).expanduser()
            if p.exists():
                path = p
        if path is None and session_id:
            path = find_transcript_for_session(session_id, load_transcripts_dir())

        last = None
        if path is not None:
            last = import_session_from_transcript(path)
        if last is None:
            last = latest_session()

        budget = load_budget()
        display_cfg = load_display()
        analytics = period_analytics(reset_day=budget.reset_day)

        import os
        use_color = (
            os.environ.get("CLAUDE_BURN_COLOR") == "1"
            or (
                os.environ.get("CLAUDE_BURN_COLOR") != "0"
                and not os.environ.get("NO_COLOR")
                and sys.stderr.isatty()
            )
        )
        line = compact_status(
            analytics,
            budget,
            last,
            max_width=display_cfg["max_width"],
            show_model_share=display_cfg["show_model_share"],
            use_color=use_color,
        )
        _emit("[claude-burn] " + line.replace("\n", "\n[claude-burn] "))
    except TimeoutError:
        _emit("[claude-burn] (timeout — skipped this turn)")
    except Exception as e:
        _emit(f"[claude-burn] (error: {type(e).__name__})")
    finally:
        try:
            signal.alarm(0)
        except (ValueError, AttributeError):
            pass

    # Always 0 — never break Claude task execution.
    return 0


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":
    main()
