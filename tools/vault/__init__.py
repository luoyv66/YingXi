"""Obsidian Vault-First Knowledge Engine (L2 Core)."""

from .engine import VaultEngine, ENGINE
from . import todo_md
from .writer import (
    AI_START_MARKER,
    AI_END_MARKER,
    parse_markdown_note,
    split_ai_and_human_sections,
    upsert_ai_section_text,
    safe_upsert_ai_section,
)

__all__ = [
    "VaultEngine",
    "ENGINE",
    "AI_START_MARKER",
    "AI_END_MARKER",
    "parse_markdown_note",
    "split_ai_and_human_sections",
    "upsert_ai_section_text",
    "safe_upsert_ai_section",
]
