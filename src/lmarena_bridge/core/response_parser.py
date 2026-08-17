from __future__ import annotations

import json
import time
from typing import Any

import structlog

from lmarena_bridge.models import (
    ChatCompletionResponse,
    ChatCompletionStreamResponse,
    ChatMessage,
    Choice,
    Usage,
)

logger = structlog.get_logger("response_parser")


class ResponseParser:
    """Normalizes upstream Arena responses into OpenAI-compatible formats.

    This module is kept as a utility for any additional response transformation
    needed beyond what the ArenaClient provides. The primary streaming/parsing
    is now handled by ArenaClient._extract_text and RequestRouter.
    """

    @staticmethod
    def _now() -> int:
        return int(time.time())

    @staticmethod
    def _safe_json(text: str) -> dict[str, Any] | None:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return None

    @classmethod
    def wrap_text_as_completion(
        cls, text: str, model: str, completion_id: str
    ) -> ChatCompletionResponse:
        """Wrap a plain text response as an OpenAI ChatCompletionResponse."""
        return ChatCompletionResponse(
            id=completion_id,
            created=cls._now(),
            model=model,
            choices=[
                Choice(
                    index=0,
                    message=ChatMessage(role="assistant", content=text),
                    finish_reason="stop",
                )
            ],
            usage=Usage(),
        )

    @classmethod
    def format_stream_chunk(
        cls,
        content: str,
        model: str,
        completion_id: str,
        finish_reason: str | None = None,
    ) -> str:
        """Format a single text chunk as an OpenAI SSE stream chunk."""
        chunk = ChatCompletionStreamResponse(
            id=completion_id,
            created=cls._now(),
            model=model,
            choices=[
                Choice(
                    index=0,
                    delta=ChatMessage(role="assistant", content=content),
                    finish_reason=finish_reason,
                )
            ],
        )
        return f"data: {chunk.model_dump_json()}\n\n"

    @classmethod
    def parse_arena_ndjson(cls, text: str) -> list[dict[str, Any]]:
        """Parse Arena's NDJSON response into a list of JSON objects."""
        results = []
        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
            # Handle SSE "data: " prefix
            if line.startswith("data: "):
                line = line[6:]
            if line == "[DONE]":
                break
            data = cls._safe_json(line)
            if data is not None:
                results.append(data)
        return results

    @classmethod
    def extract_text_from_chunks(cls, chunks: list[dict[str, Any]]) -> str:
        """Extract all text content from a list of parsed Arena chunks."""
        parts = []
        for chunk in chunks:
            text = (
                chunk.get("text")
                or chunk.get("content")
                or chunk.get("output")
                or chunk.get("response")
                or ""
            )
            if isinstance(text, str) and text:
                parts.append(text)
            # Handle nested delta/choices structures
            if "delta" in chunk:
                delta = chunk["delta"]
                if isinstance(delta, str):
                    parts.append(delta)
                elif isinstance(delta, dict):
                    parts.append(delta.get("content", ""))
            if "choices" in chunk:
                for c in chunk["choices"]:
                    if isinstance(c, dict):
                        d = c.get("delta", {})
                        if isinstance(d, dict) and d.get("content"):
                            parts.append(d["content"])
                        m = c.get("message", {})
                        if isinstance(m, dict) and m.get("content"):
                            parts.append(m["content"])
        return "".join(parts)
