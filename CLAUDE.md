# claude-burn

This repository builds `claude-burn`, a Python package and CLI for tracking Claude usage after each Claude task.

## Product Goal

Build a production-quality tool that users can install with `pip install` and use to see Claude burn metrics automatically after each Claude task.

Naming:
- Distribution: `claude-burn`
- Import: `claude_burn`
- CLI: `claude-burn`

## Non-Negotiable UX

The default display must stay compact:
- one line preferred
- two lines maximum
- only the highest-signal metrics by default
- richer analytics must stay behind explicit detail commands

Default output should prioritize only:
1. dollars used so far
2. dollars left in budget
3. tokens used in the last Claude task/chat
4. current model or dominant model share if it fits

Good default examples:
- `$12.48 used | $37.52 left | last: 18.4k tok | sonnet 62%`
- `$12.48 used | $37.52 left`
  `last: 18.4k tok | sonnet 62%`

Do not let the default output become a dashboard.

## Must-Have Features

1. Pip-installable Python package with modern `pyproject.toml` packaging.
2. Library + CLI interface.
3. Automatic or near-automatic capture after each Claude task.
4. Budget tracking with at least monthly budget, percent used, and dollars left.
5. Last-task metrics: tokens, model, actual or estimated cost.
6. Model-wise usage percentages by cost and tokens.
7. Detail mode for richer analytics on demand.
8. Local persistence with SQLite and human-editable TOML config.
9. Doctor command that explains detected data sources and whether values are actual or estimated.

## Truthfulness Rules

- Never present estimated cost as exact billed cost.
- Clearly label actual vs estimated values.
- Show metric provenance in detail views and doctor output.
- If no budget is configured, say so clearly instead of inventing “dollars left”.

## Data Source Priority

Implement the best real solution available locally, in this order:
1. local Claude logs, transcripts, session JSON, metadata, hook payloads, or usage artifacts
2. Claude Code hooks or event integration if available
3. wrapper or event capture if needed
4. transcript or session parsing fallback
5. maintainable pricing-table estimation when exact billing is unavailable

Prefer real local behavior over mock or placeholder behavior.

## Hook Rules

If this project uses a Claude hook or Claude Code integration:
- keep stdout empty if stdout is reserved for machine parsing
- send human-facing summary to stderr
- fail gracefully
- never break Claude task execution
- keep the hook path fast and robust

If a tiny hook module is used, keep it stdlib-only unless there is a very strong reason not to.

## Repo Workflow

Before major rewrites:
1. inspect this file
2. inspect `.claude/`
3. inspect current package structure and tests
4. inspect available Claude-related local data sources
5. decide the best real capture strategy

You may rewrite the implementation from scratch if that produces a cleaner v1.
Preserve `.git` and useful docs, but do not preserve weak implementation decisions out of inertia.

## Durable Progress Discipline

Long runs may compact context. To reduce drift, keep durable state on disk.

Use `.planning/STATE.md` to keep a concise running note of:
- current architecture choice
- data sources discovered
- commands already run
- current progress
- pending tasks
- blockers or risks

Update `.planning/STATE.md` after meaningful milestones so the run can recover from compaction or resume cleanly later.

## Delivery Standard

The tool should feel like a real v1, not a toy.

Engineering expectations:
- `src/` layout
- type hints throughout
- modular architecture
- solid tests for parsing, pricing, storage, analytics, and compact rendering
- editable install works locally
- CLI help is clean
- README is release-worthy

Suggested commands:
- `claude-burn init`
- `claude-burn doctor`
- `claude-burn status`
- `claude-burn last`
- `claude-burn detail`
- `claude-burn watch`
- `claude-burn budgets`

## Acceptance Criteria

Before considering the task done, verify:
- `pip install -e .` works
- `claude-burn --help` works
- default output is one line preferred, two lines max
- `claude-burn status` is compact and useful
- `claude-burn detail` exposes richer analytics
- `claude-burn doctor` clearly explains data-source detection
- budget-left behavior is correct
- last-task token usage is shown
- model-wise percentage usage is available
- tests pass
- README is good enough for first public release

## Compact Instructions

When context gets compacted, preserve these items above all else:
- the product goal: build `claude-burn` for Claude usage tracking after each Claude task
- the non-negotiable default UX: one line preferred, two lines max
- the default metrics priority: dollars used, dollars left, last-task tokens, model share
- the truthfulness rule: estimated cost must never be shown as exact cost
- the chosen data-source strategy and why it was chosen
- the files already changed
- the commands already run and their outcomes
- the remaining acceptance criteria not yet satisfied
- any open bugs, failing tests, or design risks

When compacting, prefer preserving:
- concrete file paths
- command names
- discovered local data-source paths
- test failures and fixes
- config locations
- final CLI behavior

Do not preserve long narrative explanations if a shorter actionable summary will do.
