# src/claude_burn/parser.py
# last verified against real transcript schema: 2026-04-18

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass
class TurnStats:
    input_tokens: int
    output_tokens: int
    cache_creation_tokens: int
    cache_read_tokens: int
    model: str


@dataclass
class SessionStats:
    session_id: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_tokens: int
    cache_read_tokens: int
    turn_count: int
    last_turn: Optional[TurnStats]


def parse_transcript(path: Optional[str]) -> Optional[SessionStats]:
    """
    Parse a JSONL transcript and return aggregated SessionStats.
    Returns None if path is None/empty or file contains no qualifying assistant messages.
    Never raises — all errors are swallowed silently.
    """
    if not path:
        return None

    try:
        f = open(path)
    except (FileNotFoundError, OSError):
        return None

    total_input = 0
    total_output = 0
    total_cache_creation = 0
    total_cache_read = 0
    turn_count = 0
    models_seen = []
    last_turn = None

    with f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue

            if entry.get("type") != "assistant":
                continue

            if entry.get("isSidechain", False) is True:
                continue

            usage = entry.get("message", {}).get("usage", {})

            if usage.get("output_tokens", 0) == 0:
                continue

            model = entry.get("message", {}).get("model", "unknown")

            if model == "<synthetic>":
                continue

            input_tokens = usage.get("input_tokens", 0)
            output_tokens = usage.get("output_tokens", 0)
            cache_creation_tokens = usage.get("cache_creation_input_tokens", 0)
            cache_read_tokens = usage.get("cache_read_input_tokens", 0)

            total_input += input_tokens
            total_output += output_tokens
            total_cache_creation += cache_creation_tokens
            total_cache_read += cache_read_tokens
            turn_count += 1
            models_seen.append(model)
            last_turn = TurnStats(
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_creation_tokens=cache_creation_tokens,
                cache_read_tokens=cache_read_tokens,
                model=model,
            )

    if turn_count == 0:
        return None

    if len(set(models_seen)) == 1:
        model_str = models_seen[0]
    else:
        model_str = "mixed"

    session_id = Path(path).stem

    return SessionStats(
        session_id=session_id,
        model=model_str,
        input_tokens=total_input,
        output_tokens=total_output,
        cache_creation_tokens=total_cache_creation,
        cache_read_tokens=total_cache_read,
        turn_count=turn_count,
        last_turn=last_turn,
    )
