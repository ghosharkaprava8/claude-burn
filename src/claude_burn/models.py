"""Shared dataclasses for claude-burn."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Optional


@dataclass
class BudgetConfig:
    monthly_usd: Optional[float]
    reset_day: int = 1


@dataclass
class ModelBreakdown:
    model: str
    cost_usd: float
    tokens: int
    cost_pct: float
    token_pct: float


@dataclass
class StoredSession:
    session_id: str
    project: str
    last_seen: str  # ISO timestamp
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_tokens: int
    cache_read_tokens: int
    turn_count: int
    cost_usd: float
    is_estimated: bool
    transcript_path: str
    last_turn_input_tokens: int = 0
    last_turn_output_tokens: int = 0
    last_turn_cache_creation_tokens: int = 0
    last_turn_cache_read_tokens: int = 0
    last_turn_model: str = ""
    summary: str = ""  # first user-prompt snippet

    @property
    def last_turn_tokens(self) -> int:
        """Effective tokens of just the last turn (in + out + cache_create)."""
        return (
            self.last_turn_input_tokens
            + self.last_turn_output_tokens
            + self.last_turn_cache_creation_tokens
        )

    @property
    def total_tokens(self) -> int:
        """Effective tokens this task: input + output + cache_creation.

        Cache reads excluded — they are retrievals from already-cached context,
        not new tokens the model processed this turn. Including them inflates
        the count by 10-100x in long sessions.
        """
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_creation_tokens
        )

    @property
    def gross_tokens(self) -> int:
        """All four token classes summed (incl. cache reads). Used for cost calc."""
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_creation_tokens
            + self.cache_read_tokens
        )


@dataclass
class PromptRow:
    """One user prompt + the assistant turns that responded to it."""
    timestamp: str  # ISO timestamp of user prompt
    project: str
    session_id: str
    model: str
    user_text: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: float = 0.0
    is_estimated: bool = True
    transcript_path: str = ""

    @property
    def io_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def cache_tokens(self) -> int:
        return self.cache_creation_tokens + self.cache_read_tokens


@dataclass
class PeriodAnalytics:
    period_start: date
    period_end: date
    total_cost_usd: float
    total_tokens: int
    session_count: int
    is_estimated: bool
    by_model: list[ModelBreakdown] = field(default_factory=list)
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    total_cache_creation_tokens: int = 0
    total_cache_read_tokens: int = 0
    total_turns: int = 0
