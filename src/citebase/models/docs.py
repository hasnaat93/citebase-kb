"""Documents and chunks (plan 3.4)."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from citebase.config import Group

SourceType = Literal["pdf", "docx", "md", "txt"]
DocStatus = Literal["current", "superseded", "draft"]

__all__ = ["SourceType", "DocStatus", "ControlBlock", "OutlineEntry", "DocRecord", "Chunk"]


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ControlBlock(_Frozen):
    """The block every file starts with, parsed identically from all four formats."""

    doc_id: str = Field(pattern=r"^KB-\d{3}$")
    title: str
    family: str
    version: str
    status: DocStatus
    effective_from: date | None = None
    effective_to: date | None = None
    owner: str = ""  # blank is allowed and flagged (owner_missing)
    review_due: date | None = None
    supersedes: tuple[str, ...] = ()
    superseded_by: tuple[str, ...] = ()
    access_groups: tuple[Group, ...]


class OutlineEntry(_Frozen):
    label: str  # "2.1 Alarm thresholds"
    level: int
    page: int | None = None  # PDF only


class DocRecord(_Frozen):
    control: ControlBlock
    source_file: str  # file name inside corpus/out, never an absolute path
    source_type: SourceType
    n_pages: int | None = None  # PDF only
    n_words: int = 0
    outline: tuple[OutlineEntry, ...] = ()


class Chunk(_Frozen):
    """One retrievable passage. Exactly one page (PDF), never crosses a page, no overlap."""

    passage_id: str = Field(pattern=r"^p_[0-9a-f]{8}$")
    doc_id: str = Field(pattern=r"^KB-\d{3}$")
    ordinal: int  # position within the document, from 0
    page: int | None = None  # PDF only, exactly one page; None for docx, md, txt
    section_path: tuple[str, ...] = ()  # ("2 Alarm handling", "2.1 Alarm thresholds")
    text: str
    char_start: int  # offsets into the parsed document text of the whole file
    char_end: int
    untrusted_flag: bool = False  # injection scan hit
    injection_rules: tuple[str, ...] = ()
    words: int = 0
    acl: tuple[Group, ...] = ()  # copied from the document so the ACL check needs no join
