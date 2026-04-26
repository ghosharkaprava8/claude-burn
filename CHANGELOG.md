# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-04-27

### Added
- Initial release.
- `claude-burn status` — compact one/two-line status with threshold-colored budget bar and model-mix bar.
- `claude-burn last` — most recent prompt summary.
- `claude-burn history` — granular per-prompt table with summary, tokens, cost (10 default, expandable to 50, or `--all`).
- `claude-burn detail` — full breakdown of current billing period with efficiency stats.
- `claude-burn doctor` — data source diagnosis, freshness, provenance.
- `claude-burn budgets` — view / set monthly budget + reset day.
- `claude-burn watch` — poll transcripts dir, print on change.
- `claude-burn sync` — fetch billed cost from Anthropic Admin API.
- `claude-burn import-history` — rebuild local history from transcripts.
- `claude-burn hook` — Stop-event handler (used by Claude Code).
- Auto-refresh: pricing table 24h, billed cost 6h.
- Interactive admin-key prompt during `init` (chmod 0600 storage).
- JSON output on `status`, `last`, `detail`, `history`, `doctor`, `sync`.

[Unreleased]: https://github.com/ghosharkaprava8/claude-burn/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/ghosharkaprava8/claude-burn/releases/tag/v0.1.0
