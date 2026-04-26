"""Compact + detail display formatters.

The default output must stay one line preferred, two lines max.
Default metrics priority:
  1. dollars used so far
  2. dollars left in budget
  3. tokens used in the last Claude task/chat
  4. dominant model share if it fits
"""
from __future__ import annotations

from typing import Optional

from claude_burn.models import BudgetConfig, PeriodAnalytics, StoredSession
from claude_burn.analytics import dominant_model


EST_MARK = "~"  # prefix marking estimated dollar values


def fmt_dollars(amount: float, estimated: bool = True) -> str:
    prefix = EST_MARK if estimated else ""
    return f"{prefix}${amount:.2f}"


_MODEL_COLORS = {
    "opus":   "\033[35m",   # magenta
    "sonnet": "\033[34m",   # blue
    "haiku":  "\033[32m",   # green
    "mixed":  "\033[33m",   # yellow
}
_FALLBACK_COLORS = ("\033[36m", "\033[33m", "\033[31m", "\033[37m")  # cyan, yellow, red, white
_DIM = "\033[90m"
_RESET = "\033[0m"


def _color_for(label: str, idx: int) -> str:
    return _MODEL_COLORS.get(label, _FALLBACK_COLORS[idx % len(_FALLBACK_COLORS)])


import re as _re
_ANSI_RE = _re.compile(r"\x1b\[[0-9;]*m")


def _visible_len(s: str) -> int:
    return len(_ANSI_RE.sub("", s))


_BAR_GREEN = "\033[32m"
_BAR_YELLOW = "\033[33m"
_BAR_RED = "\033[31m"


def _threshold_color(pct: float) -> str:
    if pct >= 90.0:
        return _BAR_RED
    if pct >= 60.0:
        return _BAR_YELLOW
    return _BAR_GREEN


def progress_bar(pct: float, width: int = 10, use_color: bool = False) -> str:
    """Threshold-colored progress bar.

    Filled cells: green (<60%), yellow (60-90%), red (>=90%).
    Empty cells: dim gray.
    """
    p = max(0.0, min(pct, 100.0))
    filled = int(round(p / 100.0 * width))
    filled = max(0, min(filled, width))
    if not use_color:
        return "[" + "█" * filled + "░" * (width - filled) + "]"
    color = _threshold_color(pct)
    out = "["
    if filled > 0:
        out += color + ("█" * filled) + _RESET
    if filled < width:
        out += _DIM + ("░" * (width - filled)) + _RESET
    out += "]"
    return out


def model_ratio_bar(by_model: list, width: int = 10, top_n: int = 3, use_color: bool = False) -> str:
    """Fully-filled bar split proportionally by top_n model cost shares.

    1 model → 1 color across full width.
    2 models → 2 colors.
    3+ models → top 3 colors (rest folded into 3rd).
    Colors map: opus=magenta, sonnet=blue, haiku=green, mixed=yellow, fallback=cyan/yellow/red.
    """
    if not by_model:
        return "[" + ("░" * width) + "]"
    top = list(by_model[:top_n])
    if len(by_model) > top_n:
        # Fold remainder into the last visible bucket
        rest_pct = sum(m.cost_pct for m in by_model[top_n:])
        from claude_burn.models import ModelBreakdown
        merged = ModelBreakdown(
            model=top[-1].model,
            cost_usd=top[-1].cost_usd + sum(m.cost_usd for m in by_model[top_n:]),
            tokens=top[-1].tokens,
            cost_pct=top[-1].cost_pct + rest_pct,
            token_pct=top[-1].token_pct,
        )
        top[-1] = merged

    total_share = sum(max(m.cost_pct, 0.0) for m in top) or 1.0
    cells: list[tuple[str, int]] = []
    used = 0
    for m in top[:-1]:
        n = int(round((m.cost_pct / total_share) * width))
        n = max(0, min(n, width - used))
        cells.append((m.model, n))
        used += n
    cells.append((top[-1].model, max(0, width - used)))

    if not use_color:
        # No-color render still distinguishes by char density
        chars = ("█", "▓", "▒")
        out = "["
        for idx, (_, n) in enumerate(cells):
            if n <= 0:
                continue
            out += chars[idx % len(chars)] * n
        out += "]"
        return out

    out = "["
    for idx, (label, n) in enumerate(cells):
        if n <= 0:
            continue
        out += _color_for(label, idx) + ("█" * n)
    out += _RESET + "]"
    return out


def progress_bar_split(
    pct: float,
    by_model: list,
    width: int = 10,
    use_color: bool = True,
) -> str:
    """Progress bar where the filled portion is split per model proportional to cost share.

    `by_model` is a list of ModelBreakdown ordered by cost desc.
    When use_color is False, returns the plain bar.
    """
    if not use_color or not by_model:
        return progress_bar(pct, width)
    p = max(0.0, min(pct, 100.0))
    filled = int(round(p / 100.0 * width))
    filled = max(0, min(filled, width))
    if filled == 0:
        return "[" + _DIM + "░" * width + _RESET + "]"

    total_share = sum(max(m.cost_pct, 0.0) for m in by_model) or 1.0
    cells = []
    used = 0
    for m in by_model[:-1]:
        n = int(round((m.cost_pct / total_share) * filled))
        n = max(0, min(n, filled - used))
        cells.append((m.model, n))
        used += n
    last = by_model[-1] if by_model else None
    if last is not None:
        cells.append((last.model, max(0, filled - used)))

    out = "["
    for idx, (label, n) in enumerate(cells):
        if n <= 0:
            continue
        out += _color_for(label, idx) + ("█" * n)
    out += _RESET
    if filled < width:
        out += _DIM + ("░" * (width - filled)) + _RESET
    out += "]"
    return out


def _fmt_count(n: int) -> str:
    """Tokens count. Always ends with a unit char (k/M) so suffix aligns across rows."""
    if n < 1000:
        return f"{n / 1000:.2f}k"  # e.g. 398 → "0.40k"
    if n < 10_000:
        return f"{n / 1000:.1f}k"  # 4.9k
    if n < 1_000_000:
        return f"{n // 1000}k"  # 23k
    if n < 10_000_000:
        return f"{n / 1_000_000:.1f}M"  # 1.5M
    return f"{n / 1_000_000:.0f}M"  # 12M


def fmt_tokens(n: int) -> str:
    if n < 1000:
        return f"{n} tok"
    if n < 1_000_000:
        return f"{n / 1000:.1f}k tok"
    return f"{n / 1_000_000:.2f}M tok"


def _last_segment(last: Optional[StoredSession]) -> str:
    if last is None:
        return "last: —"
    tokens = last.last_turn_tokens or last.total_tokens
    return f"last: {fmt_tokens(tokens)}"


def _model_share_segment(
    analytics: PeriodAnalytics,
    top_n: int = 3,
    use_color: bool = False,
    bar_width: int = 10,
) -> Optional[str]:
    if not analytics.by_model:
        return None
    parts: list[str] = []
    for idx, m in enumerate(analytics.by_model[:top_n]):
        if m.cost_pct <= 0:
            continue
        text = f"{m.model} {m.cost_pct:.0f}%"
        if use_color:
            text = _color_for(m.model, idx) + text + _RESET
        parts.append(text)
    if not parts:
        return None
    bar = model_ratio_bar(analytics.by_model, width=bar_width, top_n=top_n, use_color=use_color)
    return f"{bar} " + " ".join(parts)


def compact_status(
    analytics: PeriodAnalytics,
    budget: BudgetConfig,
    last: Optional[StoredSession],
    max_width: int = 120,
    show_model_share: bool = True,
    use_color: bool = False,
) -> str:
    """One- or two-line compact status.

    Layout:
      "$X used | $Y left | last: Nk tok | sonnet 62%"
    If the four-segment line exceeds max_width, falls back to two lines:
      "$X used | $Y left"
      "last: Nk tok | sonnet 62%"
    """
    used = fmt_dollars(analytics.total_cost_usd, estimated=analytics.is_estimated)
    if budget.monthly_usd is None:
        money = f"{used} used | budget: not set"
    else:
        pct = analytics.total_cost_usd / budget.monthly_usd * 100.0 if budget.monthly_usd else 0.0
        bar = progress_bar(pct, width=10, use_color=use_color)
        money = f"{used} / ${budget.monthly_usd:.0f} {bar} {pct:.0f}%"

    last_seg = _last_segment(last)
    share_seg = _model_share_segment(analytics, use_color=use_color) if show_model_share else None

    segments = [money, last_seg]
    if share_seg:
        segments.append(share_seg)

    one_line = " | ".join(segments)
    if _visible_len(one_line) <= max_width:
        return one_line

    # Two-line fallback: budget on first line, task+share on second.
    second_segments = [last_seg]
    if share_seg:
        second_segments.append(share_seg)
    return money + "\n" + " | ".join(second_segments)


def warn_near_budget(analytics: PeriodAnalytics, budget: BudgetConfig) -> Optional[str]:
    if budget.monthly_usd is None or budget.monthly_usd <= 0:
        return None
    pct = analytics.total_cost_usd / budget.monthly_usd * 100.0
    if pct >= 100.0:
        return f"⚠ over budget ({pct:.0f}%)"
    if pct >= 90.0:
        return f"⚠ {pct:.0f}% of budget used"
    if pct >= 75.0:
        return f"note: {pct:.0f}% of budget used"
    return None


def detail_report(
    analytics: PeriodAnalytics,
    budget: BudgetConfig,
    last: Optional[StoredSession],
    use_color: bool = False,
) -> str:
    lines: list[str] = []
    lines.append("claude-burn — current billing period")
    lines.append(
        f"  period:    {analytics.period_start.isoformat()} → {analytics.period_end.isoformat()}"
    )
    label = "estimated" if analytics.is_estimated else "billed (admin API)"
    lines.append(
        f"  spent:     {fmt_dollars(analytics.total_cost_usd, estimated=analytics.is_estimated)} ({label})"
    )
    if budget.monthly_usd is None:
        lines.append("  budget:    not configured (set [budget].monthly_usd in config.toml)")
    else:
        left = budget.monthly_usd - analytics.total_cost_usd
        pct = (analytics.total_cost_usd / budget.monthly_usd * 100.0) if budget.monthly_usd else 0.0
        bar = progress_bar(pct, width=20, use_color=use_color)
        lines.append(
            f"  budget:    ${budget.monthly_usd:.2f}/month  ·  "
            f"{fmt_dollars(left, estimated=analytics.is_estimated)} left  ·  {pct:.1f}% used"
        )
        lines.append(
            f"  progress:  {bar}  "
            f"{fmt_dollars(analytics.total_cost_usd, estimated=analytics.is_estimated)} of ${budget.monthly_usd:.2f}"
        )
        warn = warn_near_budget(analytics, budget)
        if warn:
            lines.append(f"  alert:     {warn}")
    lines.append(f"  sessions:  {analytics.session_count}")
    lines.append(f"  prompts:   {analytics.total_turns} (assistant turns across all sessions)")
    lines.append(f"  tokens:    {fmt_tokens(analytics.total_tokens)} effective  ·  "
                 f"{fmt_tokens(analytics.total_cache_read_tokens)} cache reads (free retrievals)")
    lines.append("")
    lines.append("efficiency:")
    turns = max(analytics.total_turns, 1)
    sessions_n = max(analytics.session_count, 1)
    in_tok = analytics.total_input_tokens
    out_tok = analytics.total_output_tokens
    cc_tok = analytics.total_cache_creation_tokens
    cr_tok = analytics.total_cache_read_tokens
    prompt_tok = in_tok + cc_tok  # what model ingests fresh per turn
    cache_pool = cr_tok + cc_tok
    cache_hit = (cr_tok / cache_pool * 100.0) if cache_pool else 0.0
    io_ratio = (in_tok / out_tok) if out_tok else 0.0
    lines.append(f"  avg per turn:   {fmt_tokens(analytics.total_tokens // turns)} effective  ·  "
                 f"{fmt_dollars(analytics.total_cost_usd / turns, estimated=analytics.is_estimated)}")
    lines.append(f"  avg per session:{fmt_tokens(analytics.total_tokens // sessions_n)}  ·  "
                 f"{analytics.total_turns / sessions_n:.1f} turns  ·  "
                 f"{fmt_dollars(analytics.total_cost_usd / sessions_n, estimated=analytics.is_estimated)}")
    lines.append(f"  prompt tokens:  in={fmt_tokens(in_tok)}  cache_create={fmt_tokens(cc_tok)}  "
                 f"→ {fmt_tokens(prompt_tok)} sent to model")
    lines.append(f"  output tokens:  {fmt_tokens(out_tok)}  ·  "
                 f"input/output ratio = {io_ratio:.1f}:1")
    lines.append(f"  cache hit rate: {cache_hit:.1f}%  "
                 f"({fmt_tokens(cr_tok)} read / {fmt_tokens(cache_pool)} pool)")
    lines.append("")
    if analytics.by_model:
        lines.append("by model (cost share / token share):")
        ratio_bar = model_ratio_bar(analytics.by_model, width=20, top_n=3, use_color=use_color)
        lines.append(f"  ratio:     {ratio_bar}")
        for m in analytics.by_model:
            lines.append(
                f"  {m.model:<8} {fmt_dollars(m.cost_usd):>10}  "
                f"{m.cost_pct:5.1f}% cost  ·  {fmt_tokens(m.tokens):>14}  {m.token_pct:5.1f}% tok"
            )
    else:
        lines.append("by model: no data yet")
    lines.append("")
    if last is not None:
        lines.append("last task (most recent turn):")
        lines.append(f"  session:   {last.session_id}  ({last.project})")
        lines.append(f"  model:     {last.last_turn_model or last.model}")
        lines.append(
            f"  tokens:    in={last.last_turn_input_tokens}  out={last.last_turn_output_tokens}  "
            f"cache_create={last.last_turn_cache_creation_tokens}  cache_read={last.last_turn_cache_read_tokens}"
        )
        lines.append(f"  effective: {fmt_tokens(last.last_turn_tokens)} (in + out + cache_create)")
        lines.append(f"  seen:      {last.last_seen}")
        lines.append("")
        lines.append("session totals (this transcript, all turns):")
        lines.append(f"  turns:     {last.turn_count}")
        lines.append(
            f"  tokens:    in={last.input_tokens}  out={last.output_tokens}  "
            f"cache_create={last.cache_creation_tokens}  cache_read={last.cache_read_tokens}"
        )
        lines.append(f"  cost:      {fmt_dollars(last.cost_usd)} (estimated)")
    else:
        lines.append("last task: none recorded yet — run `claude-burn watch` or set up the Stop hook.")
    lines.append("")
    if analytics.is_estimated:
        lines.append("note: cost values are estimates from local transcripts × public pricing table.")
        lines.append("      run `claude-burn sync` after exporting ANTHROPIC_ADMIN_API_KEY for billed values.")
    else:
        lines.append("note: cost values are billed amounts from the Anthropic Admin API (cost_report).")
    return "\n".join(lines)


def _shorten_id(sid: str, n: int = 8) -> str:
    return sid[:n] if len(sid) > n else sid


_PROJECT_PARENT_MARKERS = (
    "-projects-",
    "-works-",
    "-repos-",
    "-repositories-",
    "-code-",
    "-src-",
    "-dev-",
    "-workspace-",
    "-Documents-",
    "-Desktop-",
)


def _project_basename(p: str) -> str:
    if not p:
        return "—"
    for marker in _PROJECT_PARENT_MARKERS:
        idx = p.rfind(marker)
        if idx >= 0:
            return p[idx + len(marker):]
    return p.split("-")[-1] or "—"


def _shorten_project(p: str, n: int = 30) -> str:
    base = _project_basename(p)
    return base if len(base) <= n else "..." + base[-(n - 3):]


def _fmt_when(iso: str) -> str:
    try:
        from datetime import datetime
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt.strftime("%m-%d %H:%M")
    except Exception:
        return iso[:16]


def history_table(
    sessions: list[StoredSession],
    use_color: bool = False,
    show_index: bool = True,
    summary_width: int = 60,
    project_width: int = 20,
) -> str:
    """One row per chat. Columns: # | when | project | model | summary | tokens | cost."""
    if not sessions:
        return "no chat history yet — run a Claude task or `claude-burn import-history`."

    def _trunc(s: str, n: int) -> str:
        s = (s or "").strip()
        if not s:
            return "—"
        return s if len(s) <= n else s[: n - 3] + "..."

    rows: list[list[str]] = []
    header = ["#", "when", "project", "model", "summary", "i/o tok", "cache tok", "cost"]
    rows.append(header)
    for i, s in enumerate(sessions, 1):
        model = (s.last_turn_model or s.model).replace("claude-", "")
        io_tok = s.input_tokens + s.output_tokens
        cache_tok = s.cache_creation_tokens + s.cache_read_tokens
        rows.append([
            str(i),
            _fmt_when(s.last_seen),
            _shorten_project(s.project, project_width),
            model,
            _trunc(s.summary, summary_width),
            fmt_tokens(io_tok),
            fmt_tokens(cache_tok),
            fmt_dollars(s.cost_usd, estimated=s.is_estimated),
        ])

    widths = [max(len(r[c]) for r in rows) for c in range(len(header))]

    out: list[str] = []
    for ridx, row in enumerate(rows):
        cells: list[str] = []
        for cidx, cell in enumerate(row):
            text = cell.rjust(widths[cidx]) if cidx in (0, 5, 6, 7) else cell.ljust(widths[cidx])
            if use_color and ridx > 0:
                if cidx == 3:  # model
                    s = sessions[ridx - 1]
                    label = _model_label(s.last_turn_model or s.model)
                    text = _color_for(label, 0) + text + _RESET
                elif cidx == 4:  # summary dim
                    text = "\033[2m" + text + _RESET
                elif cidx == 6:  # cache tok dim
                    text = "\033[2m" + text + _RESET
                elif cidx == 7:  # cost threshold
                    s = sessions[ridx - 1]
                    c = _BAR_GREEN
                    if s.cost_usd >= 5.0:
                        c = _BAR_RED
                    elif s.cost_usd >= 1.0:
                        c = _BAR_YELLOW
                    text = c + text + _RESET
            cells.append(text)
        line = "  ".join(cells)
        if ridx == 0 and use_color:
            line = "\033[1m" + line + _RESET
        out.append(line)
        if ridx == 0:
            sep = "  ".join(("─" if use_color else "-") * widths[c] for c in range(len(header)))
            out.append(("\033[2m" + sep + _RESET) if use_color else sep)

    return "\n".join(out)


def prompt_history_table(
    prompts: list,
    use_color: bool = False,
    summary_width: int = 60,
    project_width: int = 16,
) -> str:
    """Per-prompt table — one row per user prompt across all sessions."""
    if not prompts:
        return "no prompt history yet — run `claude-burn import-history`."

    def _trunc(s: str, n: int) -> str:
        s = (s or "").strip()
        if not s:
            return "—"
        return s if len(s) <= n else s[: n - 3] + "..."

    rows: list[list[str]] = []
    header = ["#", "when", "project", "model", "prompt", "tokens", "cost"]
    rows.append(header)
    for i, p in enumerate(prompts, 1):
        model = (p.model or "").replace("claude-", "")
        rows.append([
            str(i),
            _fmt_when(p.timestamp),
            _shorten_project(p.project, project_width),
            model,
            _trunc(p.user_text, summary_width),
            _fmt_count(p.io_tokens),
            fmt_dollars(p.cost_usd, estimated=p.is_estimated),
        ])

    widths = [max(len(r[c]) for r in rows) for c in range(len(header))]
    out: list[str] = []
    for ridx, row in enumerate(rows):
        cells: list[str] = []
        for cidx, cell in enumerate(row):
            right_align = cidx in (0,)
            pad_total = widths[cidx] - len(cell)
            lpad = " " * pad_total if right_align else ""
            rpad = "" if right_align else " " * pad_total
            content = cell
            if use_color and ridx > 0:
                if cidx == 3:
                    label = _model_label(prompts[ridx - 1].model)
                    content = _color_for(label, 0) + cell + _RESET
                elif cidx == 4:
                    content = "\033[2m" + cell + _RESET
                elif cidx == 6:
                    p = prompts[ridx - 1]
                    c = _BAR_GREEN
                    if p.cost_usd >= 1.0:
                        c = _BAR_RED
                    elif p.cost_usd >= 0.10:
                        c = _BAR_YELLOW
                    content = c + cell + _RESET
            cells.append(lpad + content + rpad)
        line = "  ".join(cells)
        if ridx == 0 and use_color:
            line = "\033[1m" + line + _RESET
        out.append(line)
        if ridx == 0:
            sep = "  ".join(("─" if use_color else "-") * widths[c] for c in range(len(header)))
            out.append(("\033[2m" + sep + _RESET) if use_color else sep)
    return "\n".join(out)


def _model_label(model: str) -> str:
    n = model.replace("claude-", "")
    if "opus" in n:
        return "opus"
    if "sonnet" in n:
        return "sonnet"
    if "haiku" in n:
        return "haiku"
    return "mixed"


def last_only(last: Optional[StoredSession]) -> str:
    if last is None:
        return "last: no task recorded yet"
    last_tok = last.last_turn_tokens or last.total_tokens
    model = last.last_turn_model or last.model
    return (
        f"last turn: {fmt_tokens(last_tok)} | {model} | "
        f"session total: {last.turn_count} turns, {fmt_dollars(last.cost_usd)} (est)"
    )
