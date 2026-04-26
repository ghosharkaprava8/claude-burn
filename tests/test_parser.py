# tests/test_parser.py

import os
import tempfile
import pytest
from pathlib import Path

from claude_burn.parser import parse_transcript, SessionStats, TurnStats

FIXTURE = str(Path(__file__).parent / "fixtures" / "sample.jsonl")


class TestParseTranscriptGuards:
    """PARSE-06: Guard against absent/empty transcript_path"""

    def test_none_path_returns_none(self):
        assert parse_transcript(None) is None

    def test_empty_string_returns_none(self):
        assert parse_transcript("") is None

    def test_nonexistent_file_returns_none(self):
        assert parse_transcript("/nonexistent/path/to/file.jsonl") is None

    def test_empty_file_returns_none(self):
        with tempfile.NamedTemporaryFile(suffix=".jsonl", mode="w", delete=False) as f:
            f.write("")
            name = f.name
        try:
            assert parse_transcript(name) is None
        finally:
            os.unlink(name)


class TestParseTranscriptFiltering:
    """PARSE-02, PARSE-03: isSidechain and synthetic filtering"""

    def test_sidechain_messages_excluded(self):
        """Messages with isSidechain=true must not contribute to session totals."""
        content = (
            '{"type":"assistant","isSidechain":true,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tokens":9999,"output_tokens":9999,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":"end_turn"},"uuid":"u1"}\n'
            '{"type":"assistant","isSidechain":false,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tokens":100,"output_tokens":200,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":"end_turn"},"uuid":"u2"}\n'
        )
        with tempfile.NamedTemporaryFile(suffix=".jsonl", mode="w", delete=False) as f:
            f.write(content)
            name = f.name
        try:
            stats = parse_transcript(name)
            assert stats is not None
            assert stats.input_tokens == 100
            assert stats.output_tokens == 200
            assert stats.turn_count == 1
        finally:
            os.unlink(name)

    def test_synthetic_model_excluded(self):
        """Messages with model='<synthetic>' must be skipped."""
        content = (
            '{"type":"assistant","isSidechain":false,"message":{"model":"<synthetic>",'
            '"usage":{"input_tokens":0,"output_tokens":0,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":"end_turn"},"uuid":"u1"}\n'
            '{"type":"assistant","isSidechain":false,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tokens":100,"output_tokens":200,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":"end_turn"},"uuid":"u2"}\n'
        )
        with tempfile.NamedTemporaryFile(suffix=".jsonl", mode="w", delete=False) as f:
            f.write(content)
            name = f.name
        try:
            stats = parse_transcript(name)
            assert stats is not None
            assert stats.turn_count == 1
            assert stats.model != "<synthetic>"
        finally:
            os.unlink(name)

    def test_zero_output_tokens_excluded(self):
        """PARSE-02: streaming partials (output_tokens=0) must be excluded."""
        content = (
            '{"type":"assistant","isSidechain":false,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tokens":50,"output_tokens":0,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":null},"uuid":"u1"}\n'
            '{"type":"assistant","isSidechain":false,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tokens":100,"output_tokens":200,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":"end_turn"},"uuid":"u2"}\n'
        )
        with tempfile.NamedTemporaryFile(suffix=".jsonl", mode="w", delete=False) as f:
            f.write(content)
            name = f.name
        try:
            stats = parse_transcript(name)
            assert stats is not None
            assert stats.input_tokens == 100
            assert stats.turn_count == 1
        finally:
            os.unlink(name)

    def test_only_sidechain_returns_none(self):
        """If all messages are sidechain, no qualifying turns → return None."""
        content = (
            '{"type":"assistant","isSidechain":true,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tokens":100,"output_tokens":200,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":"end_turn"},"uuid":"u1"}\n'
        )
        with tempfile.NamedTemporaryFile(suffix=".jsonl", mode="w", delete=False) as f:
            f.write(content)
            name = f.name
        try:
            assert parse_transcript(name) is None
        finally:
            os.unlink(name)


class TestParseTranscriptErrorHandling:
    """PARSE-01: Per-line error handling"""

    def test_malformed_line_skipped(self):
        """Truncated/malformed JSON lines must be skipped; surrounding lines processed."""
        content = (
            '{"type":"assistant","isSidechain":false,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tokens":100,"output_tokens":200,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":"end_turn"},"uuid":"u1"}\n'
            '{"type":"assistant","isSidechain":false,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tok\n'
            '{"type":"assistant","isSidechain":false,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tokens":300,"output_tokens":400,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":"end_turn"},"uuid":"u3"}\n'
        )
        with tempfile.NamedTemporaryFile(suffix=".jsonl", mode="w", delete=False) as f:
            f.write(content)
            name = f.name
        try:
            stats = parse_transcript(name)
            assert stats is not None
            assert stats.turn_count == 2
            assert stats.input_tokens == 400
        finally:
            os.unlink(name)


class TestParseTranscriptTotals:
    """PARSE-04, PARSE-05: Token extraction and session totals"""

    def test_fixture_session_totals(self):
        """Use sample.jsonl fixture to verify all four token fields summed correctly."""
        stats = parse_transcript(FIXTURE)
        assert stats is not None
        assert stats.turn_count == 4
        assert stats.input_tokens == 1000
        assert stats.output_tokens == 2600
        assert stats.cache_creation_tokens == 1700
        assert stats.cache_read_tokens == 14000

    def test_fixture_last_turn_delta(self):
        """Last qualifying turn's individual stats are captured in last_turn."""
        stats = parse_transcript(FIXTURE)
        assert stats is not None
        assert stats.last_turn is not None
        assert stats.last_turn.input_tokens == 400
        assert stats.last_turn.output_tokens == 800
        assert stats.last_turn.cache_creation_tokens == 200
        assert stats.last_turn.cache_read_tokens == 5000
        assert stats.last_turn.model == "claude-haiku-4-5"

    def test_fixture_mixed_model(self):
        """When multiple models appear, SessionStats.model == 'mixed'."""
        stats = parse_transcript(FIXTURE)
        assert stats is not None
        assert stats.model == "mixed"

    def test_single_model_not_mixed(self):
        """When all turns use the same model, model field = that model name."""
        content = (
            '{"type":"assistant","isSidechain":false,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tokens":100,"output_tokens":200,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":"end_turn"},"uuid":"u1"}\n'
            '{"type":"assistant","isSidechain":false,"message":{"model":"claude-sonnet-4-6",'
            '"usage":{"input_tokens":100,"output_tokens":200,"cache_creation_input_tokens":0,'
            '"cache_read_input_tokens":0},"stop_reason":"end_turn"},"uuid":"u2"}\n'
        )
        with tempfile.NamedTemporaryFile(suffix=".jsonl", mode="w", delete=False) as f:
            f.write(content)
            name = f.name
        try:
            stats = parse_transcript(name)
            assert stats is not None
            assert stats.model == "claude-sonnet-4-6"
        finally:
            os.unlink(name)

    def test_session_id_from_filename(self):
        """session_id is the file stem (no extension), not from JSONL content."""
        stats = parse_transcript(FIXTURE)
        assert stats is not None
        assert stats.session_id == "sample"
