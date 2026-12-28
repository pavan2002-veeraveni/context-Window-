"""Explicit tokenizer interface with tiktoken support and deterministic local fallback."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from typing import Sequence

MESSAGE_OVERHEAD_TOKENS = 4  # Consistent role/message framing overhead per message


class Tokenizer(ABC):
    """Abstract tokenizer interface so production and tests share one contract."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Explicit tokenizer identifier recorded in every run."""

    @abstractmethod
    def count_text(self, text: str) -> int:
        """Count tokens in a plain text string."""

    def count_message(self, message: dict[str, str]) -> int:
        """Count tokens for a single message including consistent framing overhead."""
        content = message.get("content", "")
        return self.count_text(content) + MESSAGE_OVERHEAD_TOKENS

    def count_messages(self, messages: Sequence[dict[str, str]]) -> int:
        """Count total tokens for a sequence of messages."""
        return sum(self.count_message(m) for m in messages)


class DeterministicFakeTokenizer(Tokenizer):
    """Deterministic word/punctuation tokenizer for offline runs and fast unit tests.

    Clearly labeled as a deterministic local tokenizer — never claimed to be exact
    for any external proprietary model.
    """

    _TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)

    @property
    def name(self) -> str:
        return "deterministic-local-word-v1"

    def count_text(self, text: str) -> int:
        if not text:
            return 0
        return len(self._TOKEN_RE.findall(text))


class TiktokenTokenizer(Tokenizer):
    """Wrapper around pinned tiktoken (cl100k_base) with explicit model labeling."""

    def __init__(self, encoding_name: str = "cl100k_base") -> None:
        import tiktoken  # type: ignore

        self._encoding_name = encoding_name
        self._enc = tiktoken.get_encoding(encoding_name)

    @property
    def name(self) -> str:
        return f"tiktoken:{self._encoding_name}"

    def count_text(self, text: str) -> int:
        if not text:
            return 0
        return len(self._enc.encode(text))


def get_tokenizer(kind: str = "auto") -> Tokenizer:
    """Resolve configured tokenizer.

    - 'deterministic': always uses DeterministicFakeTokenizer.
    - 'tiktoken': requires tiktoken package.
    - 'auto': uses tiktoken if installed, otherwise falls back to DeterministicFakeTokenizer.
    """
    if kind == "deterministic":
        return DeterministicFakeTokenizer()
    if kind == "tiktoken":
        return TiktokenTokenizer("cl100k_base")
    try:
        return TiktokenTokenizer("cl100k_base")
    except ImportError:
        return DeterministicFakeTokenizer()
