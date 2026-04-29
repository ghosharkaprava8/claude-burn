"""claude-burn command-line interface."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Optional

import click

ADMIN_KEYS_URL = "https://console.anthropic.com/settings/admin-keys"
ADMIN_KEY_PREFIX = "sk-ant-admin"


def _read_clipboard() -> str:
    """Best-effort cross-platform clipboard read. Returns empty string if unavailable."""
    candidates = []
    if sys.platform == "darwin":
        candidates.append(["pbpaste"])
    elif sys.platform.startswith("linux"):
        if shutil.which("wl-paste"):
            candidates.append(["wl-paste", "-n"])
        if shutil.which("xclip"):
            candidates.append(["xclip", "-selection", "clipboard", "-o"])
        if shutil.which("xsel"):
            candidates.append(["xsel", "--clipboard", "--output"])
    elif sys.platform == "win32":
        candidates.append(["powershell.exe", "-NoProfile", "-Command", "Get-Clipboard"])
    for cmd in candidates:
        try:
            out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL, timeout=2).decode("utf-8", "replace")
            return out.strip()
        except Exception:
            continue
    return ""


def _capture_admin_key_via_browser() -> Optional[str]:
    """Open Console admin-keys page, poll clipboard up to ~30s for an admin key. Falls back to hidden prompt."""
    click.echo(f"Opening {ADMIN_KEYS_URL} ...")
    try:
        webbrowser.open(ADMIN_KEYS_URL)
    except Exception:
        click.echo(f"(could not auto-open; visit manually: {ADMIN_KEYS_URL})")
    click.echo("Create a key and copy it. claude-burn will pick it up from your clipboard automatically.")
    click.echo("Waiting up to 30s for clipboard... (Ctrl-C to paste manually)")
    seen_initial = _read_clipboard()
    deadline = time.time() + 30
    try:
        while time.time() < deadline:
            cb = _read_clipboard()
            if cb and cb != seen_initial and cb.startswith(ADMIN_KEY_PREFIX):
                click.echo("captured key from clipboard.")
                return cb
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    click.echo("clipboard timeout / no admin key detected.")
    key = click.prompt("paste admin API key (hidden)", hide_input=True, default="", show_default=False).strip()
    return key or None

from claude_burn import __version__
from claude_burn.analytics import (
    backfill_history,
    billing_period,
    import_session_from_transcript,
    period_analytics,
)
from claude_burn.sources.console_api import (
    AdminApiError,
    ENV_KEY as ADMIN_KEY_ENV,
    admin_key_present,
    fetch_cost_report,
)
from claude_burn.config import (
    config_path,
    db_path,
    ensure_dirs,
    load_admin_api_key,
    load_budget,
    load_display,
    load_transcripts_dir,
    save_admin_api_key,
    write_default_config,
)
from claude_burn.display import (
    compact_status,
    detail_report,
    fmt_dollars,
    fmt_tokens,
    history_table,
    last_only,
    prompt_history_table,
    warn_near_budget,
)
from claude_burn.sources.transcripts import (
    default_transcripts_dir,
    find_transcripts,
    latest_transcript,
)
from claude_burn import storage
from claude_burn import hook as hook_module
from claude_burn.claude_settings import register_stop_hook


@click.group(invoke_without_command=True)
@click.version_option(__version__, prog_name="claude-burn")
@click.pass_context
def cli(ctx: click.Context) -> None:
    """claude-burn — compact Claude usage tracking after each Claude task."""
    if ctx.invoked_subcommand is None:
        ctx.invoke(status)


@cli.command()
@click.option("--force", is_flag=True, help="Overwrite existing config.")
@click.option("--no-backfill", is_flag=True, help="Skip importing existing transcripts.")
@click.option("--no-prompt", is_flag=True, help="Skip interactive admin-key prompt.")
@click.option("--no-hook", is_flag=True, help="Skip registering the Stop hook in ~/.claude/settings.json.")
def init(force: bool, no_backfill: bool, no_prompt: bool, no_hook: bool) -> None:
    """Create config + db, backfill transcripts, optionally connect Admin API for billed cost."""
    ensure_dirs()
    cfg, created = write_default_config(force=force)
    storage.init_db()
    click.echo(f"config: {cfg} {'(created)' if created else '(unchanged)'}")
    click.echo(f"db:     {db_path()}")
    if not no_backfill:
        td = load_transcripts_dir()
        n = backfill_history(transcripts_dir=td)
        click.echo(f"backfill: imported {n} session(s) from {td}")

    if not no_hook:
        try:
            status, bak = register_stop_hook()
        except RuntimeError as e:
            click.echo(f"hook: skipped ({e})", err=True)
        else:
            if status == "exists":
                click.echo("hook: already registered in ~/.claude/settings.json")
            elif status == "created":
                click.echo("hook: created ~/.claude/settings.json with Stop hook")
            else:
                click.echo(f"hook: added Stop hook to ~/.claude/settings.json (backup: {bak.name})")

    interactive = not no_prompt and sys.stdin.isatty()
    admin_connected = bool(load_admin_api_key())

    if interactive and not admin_connected:
        click.echo("")
        click.echo("Connect Anthropic Admin API?")
        click.echo("  Used only to read your real-time Claude billing usage and monthly limits.")
        click.echo("  Key stored locally (chmod 0600). No telemetry, no network beyond Anthropic.")
        if click.confirm("Grant access?", default=True):
            key = _capture_admin_key_via_browser()
            if key and key.startswith(ADMIN_KEY_PREFIX):
                p = save_admin_api_key(key)
                click.echo(f"saved to {p}")
                budget = load_budget()
                start, end = billing_period(reset_day=budget.reset_day)
                try:
                    report = fetch_cost_report(start, end, api_key=key)
                    payload = {
                        "period_start": report.period_start.isoformat(),
                        "period_end": report.period_end.isoformat(),
                        "total_usd": report.total_usd,
                        "currency": report.currency,
                        "by_model": report.by_model,
                        "fetched_at": report.fetched_at,
                        "pages": report.raw_pages,
                    }
                    storage.set_meta("billed_report", json.dumps(payload))
                    click.echo(f"synced billed cost: ${report.total_usd:.2f} for {start} → {end}")
                    admin_connected = True
                except AdminApiError as e:
                    click.echo(f"sync failed: {e}", err=True)
            elif key:
                click.echo(f"key did not match expected prefix '{ADMIN_KEY_PREFIX}'. skipped.", err=True)

    if interactive and not admin_connected and load_budget().monthly_usd is None:
        click.echo("")
        click.echo("Set a monthly budget so status can show dollars left.")
        if click.confirm("Set monthly budget now?", default=True):
            amount = click.prompt("monthly budget USD", type=float, default=50.0)
            reset = click.prompt("billing reset day (1-28)", type=int, default=1)
            p = config_path()
            text = p.read_text()
            text = _update_toml_value(text, "monthly_usd", str(float(amount)))
            text = _update_toml_value(text, "reset_day", str(max(1, min(int(reset), 28))))
            p.write_text(text)
            click.echo(f"budget: ${float(amount):.2f}/month · reset day {max(1, min(int(reset), 28))}")

    click.echo("")
    click.echo("done. Try: claude-burn status")


@cli.command()
@click.option("--json", "json_out", is_flag=True, help="Emit machine-readable JSON.")
def doctor(json_out: bool) -> None:
    """Diagnose detected data sources and how values are computed."""
    td = load_transcripts_dir()
    files = find_transcripts(td)
    latest = latest_transcript(td)
    budget = load_budget()
    cfg = config_path()
    db = db_path()

    has_admin = bool(load_admin_api_key())
    pricing_cache = Path.home() / ".claude-burn" / "prices.json"
    pricing_age = None
    if pricing_cache.exists():
        try:
            from datetime import datetime as _dt, timezone as _tz
            mtime = _dt.fromtimestamp(pricing_cache.stat().st_mtime, tz=_tz.utc)
            age_h = (_dt.now(_tz.utc) - mtime).total_seconds() / 3600
            pricing_age = f"{mtime.strftime('%Y-%m-%d %H:%M UTC')} ({age_h:.1f}h ago)"
        except Exception:
            pass

    billed_meta_raw = storage.get_meta("billed_report")
    billed_meta = None
    if billed_meta_raw:
        try:
            billed_meta = json.loads(billed_meta_raw)
        except Exception:
            billed_meta = None

    info = {
        "version": __version__,
        "config_path": str(cfg),
        "config_exists": cfg.exists(),
        "db_path": str(db),
        "db_exists": db.exists(),
        "transcripts_dir": str(td),
        "transcripts_dir_exists": td.exists(),
        "transcript_count": len(files),
        "latest_transcript": str(latest) if latest else None,
        "budget_configured": budget.monthly_usd is not None,
        "budget_monthly_usd": budget.monthly_usd,
        "reset_day": budget.reset_day,
        "admin_api_key_set": has_admin,
        "admin_api_env_var": ADMIN_KEY_ENV,
        "billed_cost_available": billed_meta is not None,
        "billed_period": (
            f"{billed_meta['period_start']} → {billed_meta['period_end']}"
            if billed_meta else None
        ),
        "billed_total_usd": billed_meta.get("total_usd") if billed_meta else None,
        "billed_fetched_at": billed_meta.get("fetched_at") if billed_meta else None,
        "cost_provenance": (
            "billed (Anthropic Admin API cost_report)"
            if billed_meta else
            "estimated from local transcript token counts × public pricing table"
        ),
        "pricing_cache_path": str(pricing_cache),
        "pricing_cache_fetched": pricing_age,
        "pricing_ttl_hours": 24,
        "billed_ttl_hours": 6,
    }
    if json_out:
        click.echo(json.dumps(info, indent=2))
        return

    click.echo("claude-burn doctor")
    click.echo(f"  version:         {info['version']}")
    click.echo(f"  config:          {info['config_path']} ({'ok' if info['config_exists'] else 'missing — run claude-burn init'})")
    click.echo(f"  db:              {info['db_path']} ({'ok' if info['db_exists'] else 'missing — run claude-burn init'})")
    click.echo(f"  transcripts dir: {info['transcripts_dir']} ({'ok' if info['transcripts_dir_exists'] else 'missing'})")
    click.echo(f"  transcript count: {info['transcript_count']}")
    click.echo(f"  latest:          {info['latest_transcript'] or '—'}")
    if budget.monthly_usd is None:
        click.echo("  budget:          not configured  (edit config.toml to set [budget].monthly_usd)")
    else:
        click.echo(f"  budget:          ${budget.monthly_usd:.2f}/month, reset day {budget.reset_day}")
    click.echo(f"  pricing cache:   {pricing_age or 'not yet fetched'} (TTL 24h)")
    if has_admin:
        click.echo(f"  admin API key:   set (env or config)")
    else:
        click.echo(f"  admin API key:   not set — run `claude-burn init` to add (or export {ADMIN_KEY_ENV})")
    if billed_meta:
        click.echo(
            f"  billed cost:     ${billed_meta.get('total_usd', 0):.2f} for "
            f"{billed_meta.get('period_start')} → {billed_meta.get('period_end')} "
            f"(synced {billed_meta.get('fetched_at')}, TTL 6h auto-refresh)"
        )
        click.echo("  cost provenance: BILLED — Anthropic Admin API cost_report.")
    else:
        click.echo("  billed cost:     not synced — values are estimates labeled with ~")
        click.echo("  cost provenance: estimated — local transcripts × public pricing table.")


@cli.command()
@click.option("--json", "json_out", is_flag=True, help="Emit JSON.")
def status(json_out: bool) -> None:
    """Compact one/two-line status. Default output."""
    budget = load_budget()
    display_cfg = load_display()
    analytics = period_analytics(reset_day=budget.reset_day)
    last = storage.latest_session()
    if json_out:
        out = {
            "spent_usd": analytics.total_cost_usd,
            "budget_monthly_usd": budget.monthly_usd,
            "budget_left_usd": (
                None if budget.monthly_usd is None else budget.monthly_usd - analytics.total_cost_usd
            ),
            "session_count": analytics.session_count,
            "estimated": True,
            "last": (
                None
                if last is None
                else {
                    "session_id": last.session_id,
                    "model": last.model,
                    "tokens": last.total_tokens,
                    "cost_usd": last.cost_usd,
                }
            ),
            "by_model": [
                {"model": m.model, "cost_usd": m.cost_usd, "cost_pct": m.cost_pct}
                for m in analytics.by_model
            ],
        }
        click.echo(json.dumps(out, indent=2))
        return
    color = _use_color()
    line = compact_status(
        analytics,
        budget,
        last,
        max_width=display_cfg["max_width"],
        show_model_share=display_cfg["show_model_share"],
        use_color=color,
    )
    click.echo(line, color=color)
    warn = warn_near_budget(analytics, budget)
    if warn:
        click.echo(warn, err=True)


@cli.command()
@click.option("--json", "json_out", is_flag=True, help="Emit JSON.")
def last(json_out: bool) -> None:
    """Show metrics for the most recent Claude task."""
    s = storage.latest_session()
    if json_out:
        if s is None:
            click.echo(json.dumps(None))
            return
        click.echo(
            json.dumps(
                {
                    "session_id": s.session_id,
                    "project": s.project,
                    "model": s.model,
                    "turn_count": s.turn_count,
                    "input_tokens": s.input_tokens,
                    "output_tokens": s.output_tokens,
                    "cache_creation_tokens": s.cache_creation_tokens,
                    "cache_read_tokens": s.cache_read_tokens,
                    "total_tokens": s.total_tokens,
                    "cost_usd_est": s.cost_usd,
                    "last_seen": s.last_seen,
                    "transcript_path": s.transcript_path,
                },
                indent=2,
            )
        )
        return
    click.echo(last_only(s))


@cli.command()
@click.option("--json", "json_out", is_flag=True, help="Emit JSON.")
def detail(json_out: bool) -> None:
    """Richer breakdown: budget, model shares, last task."""
    budget = load_budget()
    analytics = period_analytics(reset_day=budget.reset_day)
    last_s = storage.latest_session()
    if json_out:
        click.echo(
            json.dumps(
                {
                    "period_start": analytics.period_start.isoformat(),
                    "period_end": analytics.period_end.isoformat(),
                    "total_cost_usd_est": analytics.total_cost_usd,
                    "total_tokens": analytics.total_tokens,
                    "session_count": analytics.session_count,
                    "budget_monthly_usd": budget.monthly_usd,
                    "by_model": [
                        {
                            "model": m.model,
                            "cost_usd": m.cost_usd,
                            "cost_pct": m.cost_pct,
                            "tokens": m.tokens,
                            "token_pct": m.token_pct,
                        }
                        for m in analytics.by_model
                    ],
                    "last": None
                    if last_s is None
                    else {
                        "session_id": last_s.session_id,
                        "model": last_s.model,
                        "tokens": last_s.total_tokens,
                        "cost_usd_est": last_s.cost_usd,
                        "last_seen": last_s.last_seen,
                    },
                },
                indent=2,
            )
        )
        return
    color = _use_color()
    click.echo(detail_report(analytics, budget, last_s, use_color=color), color=color)


@cli.command()
@click.option("--monthly", "monthly", type=float, default=None, help="Set monthly budget USD.")
@click.option("--reset-day", "reset_day", type=int, default=None, help="Set budget reset day (1-28).")
@click.option("--clear", is_flag=True, help="Clear monthly budget.")
def budgets(monthly: Optional[float], reset_day: Optional[int], clear: bool) -> None:
    """View or update budget configuration."""
    p = config_path()
    if not p.exists():
        ensure_dirs()
        write_default_config()

    if monthly is not None or reset_day is not None or clear:
        text = p.read_text()
        text = _update_toml_value(text, "monthly_usd", "" if clear else (str(monthly) if monthly is not None else None))
        if reset_day is not None:
            text = _update_toml_value(text, "reset_day", str(max(1, min(reset_day, 28))))
        p.write_text(text)

    b = load_budget()
    if b.monthly_usd is None:
        click.echo("budget: not configured")
    else:
        click.echo(f"budget: ${b.monthly_usd:.2f}/month  ·  reset day {b.reset_day}")
    click.echo(f"config: {p}")


def _update_toml_value(text: str, key: str, new_value: Optional[str]) -> str:
    """Tiny in-place TOML-line updater for `key = value` lines (commented or not).
    new_value=None: no change. new_value="": comment the line out.
    Otherwise sets the line to `key = <new_value>` preserving section context.
    """
    if new_value is None:
        return text
    lines = text.splitlines()
    found = False
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if not stripped:
            continue
        bare = stripped.lstrip("#").lstrip()
        if bare.startswith(key + " ") or bare.startswith(key + "="):
            if new_value == "":
                if not stripped.startswith("#"):
                    lines[i] = "# " + line
            else:
                lines[i] = f"{key} = {new_value}"
            found = True
            break
    if not found and new_value != "":
        lines.append(f"{key} = {new_value}")
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


@cli.command()
@click.option("--interval", "interval", type=float, default=5.0, help="Polling interval in seconds.")
@click.option("--once", is_flag=True, help="Scan once and exit.")
def watch(interval: float, once: bool) -> None:
    """Watch the transcripts dir; on change, ingest the latest transcript and print compact status."""
    td = load_transcripts_dir()
    seen_mtime = 0.0
    if not td.exists():
        click.echo(f"transcripts dir not found: {td}", err=True)
        sys.exit(1)
    while True:
        latest = latest_transcript(td)
        if latest is not None:
            try:
                m = latest.stat().st_mtime
            except OSError:
                m = 0.0
            if m > seen_mtime:
                seen_mtime = m
                import_session_from_transcript(latest)
                budget = load_budget()
                disp = load_display()
                analytics = period_analytics(reset_day=budget.reset_day)
                last_s = storage.latest_session()
                color = _use_color()
                click.echo(
                    compact_status(
                        analytics, budget, last_s,
                        max_width=disp["max_width"], show_model_share=disp["show_model_share"],
                        use_color=color,
                    ),
                    color=color,
                )
        if once:
            return
        try:
            time.sleep(interval)
        except KeyboardInterrupt:
            return


@cli.command(hidden=False)
def hook() -> None:
    """Stop-hook entry point (reads JSON from stdin, prints summary to stderr)."""
    sys.exit(hook_module.run())


@cli.command()
@click.option("--limit", "limit", type=int, default=10, help="Max prompts to show (default 10, max 50 unless --by-session).")
@click.option("--expand", is_flag=True, help="Show 50 prompts (or 25 sessions with --by-session).")
@click.option("--all", "show_all", is_flag=True, help="Show all in history.")
@click.option("--by-session", "by_session", is_flag=True, help="Group by session instead of individual prompts.")
@click.option("--json", "json_out", is_flag=True, help="Emit JSON.")
def history(limit: int, expand: bool, show_all: bool, by_session: bool, json_out: bool) -> None:
    """Show chat history — individual prompts (default) or sessions (--by-session)."""
    if not by_session:
        from claude_burn.analytics import recent_prompts
        cap = 10_000 if show_all else (50 if expand else min(max(1, limit), 50))
        prompts = recent_prompts(transcripts_dir=load_transcripts_dir(), limit=cap)
        if json_out:
            click.echo(json.dumps([
                {
                    "timestamp": p.timestamp,
                    "project": p.project,
                    "session_id": p.session_id,
                    "model": p.model,
                    "prompt": p.user_text,
                    "input_tokens": p.input_tokens,
                    "output_tokens": p.output_tokens,
                    "cache_creation_tokens": p.cache_creation_tokens,
                    "cache_read_tokens": p.cache_read_tokens,
                    "cost_usd_est": p.cost_usd,
                }
                for p in prompts
            ], indent=2))
            return
        color = _use_color()
        click.echo(prompt_history_table(prompts, use_color=color), color=color)
        if not show_all:
            click.echo(f"\n…showing {len(prompts)} most-recent prompts. `--expand` for 50, `--all` for everything, `--limit N` (max 50), `--by-session` to group by chat.")
        return
    all_sess = storage.all_sessions()
    total = len(all_sess)
    if show_all:
        sessions = all_sess
    elif expand:
        sessions = all_sess[:25]
    else:
        sessions = all_sess[:max(1, limit)]
    if json_out:
        click.echo(json.dumps([
            {
                "session_id": s.session_id,
                "project": s.project,
                "last_seen": s.last_seen,
                "model": s.last_turn_model or s.model,
                "turns": s.turn_count,
                "last_turn_tokens": s.last_turn_tokens,
                "tokens": s.total_tokens,
                "cache_read_tokens": s.cache_read_tokens,
                "cost_usd_est": s.cost_usd,
                "summary": s.summary,
                "transcript_path": s.transcript_path,
            }
            for s in sessions
        ], indent=2))
        return
    color = _use_color()
    click.echo(history_table(sessions, use_color=color), color=color)
    shown = len(sessions)
    if shown < total:
        if not expand and not show_all:
            click.echo(f"\n…showing {shown} of {total} sessions. `--expand` for 25, `--all` for everything, `--limit N` to pick.")
        else:
            click.echo(f"\n…showing {shown} of {total} sessions. `--all` for everything.")


@cli.command()
@click.option("--api-key", "api_key", default=None, help=f"Admin API key (else read from ${ADMIN_KEY_ENV}).")
@click.option("--json", "json_out", is_flag=True, help="Emit JSON.")
def sync(api_key: Optional[str], json_out: bool) -> None:
    """Fetch billed cost from Anthropic Admin API for the current billing period."""
    budget = load_budget()
    start, end = billing_period(reset_day=budget.reset_day)
    key = api_key or load_admin_api_key()
    try:
        report = fetch_cost_report(start, end, api_key=key)
    except AdminApiError as e:
        click.echo(f"sync failed: {e}", err=True)
        sys.exit(2)

    payload = {
        "period_start": report.period_start.isoformat(),
        "period_end": report.period_end.isoformat(),
        "total_usd": report.total_usd,
        "currency": report.currency,
        "by_model": report.by_model,
        "fetched_at": report.fetched_at,
        "pages": report.raw_pages,
    }
    storage.set_meta("billed_report", json.dumps(payload))

    if json_out:
        click.echo(json.dumps(payload, indent=2))
        return
    click.echo(
        f"synced billed cost: ${report.total_usd:.2f} {report.currency} "
        f"for {report.period_start} → {report.period_end} "
        f"({report.raw_pages} page(s), {len(report.by_model)} model(s))"
    )
    if report.by_model:
        for model, amount in sorted(report.by_model.items(), key=lambda kv: -kv[1])[:8]:
            click.echo(f"  {model:<40} ${amount:.2f}")


@cli.command(name="import-history")
@click.option(
    "--transcripts-dir",
    type=click.Path(exists=False, path_type=Path),
    default=None,
    help="Override transcripts directory.",
)
def import_history(transcripts_dir: Optional[Path]) -> None:
    """Backfill the SQLite history from existing JSONL transcripts."""
    td = transcripts_dir or load_transcripts_dir()
    n = backfill_history(transcripts_dir=td)
    click.echo(f"imported {n} session(s) from {td}")


def _use_color() -> bool:
    """Color when stdout is a TTY and NO_COLOR is unset, or CLAUDE_BURN_COLOR=1."""
    import os
    if os.environ.get("CLAUDE_BURN_COLOR") == "1":
        return True
    if os.environ.get("CLAUDE_BURN_COLOR") == "0":
        return False
    if os.environ.get("NO_COLOR"):
        return False
    try:
        return sys.stdout.isatty()
    except Exception:
        return False


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
