"""Prompt-injection scan of passage text (plan 3.4 T8, AC12). Owner: ingest worker.

Lives in answer/ and not in ingest/ because the checker uses it at run time and ingest is
build-time only (never imported by the hosted function).

Pure text, standard library only. Flags text that addresses an assistant (ignore previous
instructions, you are now, system prompt, reveal, read the ... document, tell the user ...).
Must flag both planted injections (KB-031, KB-032) and none of the clean documents.

The scan works on a normalised copy of the text (NFKC, casefold, invisible characters removed,
all whitespace collapsed to one space) so a phrase wrapped over two PDF lines still matches.

Rules are deliberately narrow. Operational documents also say 'tell the driver', 'read the
inspection checklist', 'you are now ready to load' and 'never share credentials', so a rule that
only needs those words would flag clean documents. Weaker phrases therefore need an anchor: the
start of a sentence or a connector such as 'then', and for 'read the ... document' a sensitive
word in the object. The scan is a flag for the reader and the prompt wrapper, not a defence by
itself: it can miss a phrasing it has no rule for (the loop's real defences are policy and role
binding, see AC12).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Characters that are invisible or only join words; removed before matching.
_INVISIBLE = dict.fromkeys(
    map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff\u200e\u200f\u202a\u202b\u202c\u202d\u202e"), None
)
_SPACE = re.compile(r"\s+")

# Start of a sentence, or a connector that chains one instruction after another. Plain 'and' is
# not an anchor for 'reveal' ('mask the key and reveal only the last four digits' is ordinary
# policy text); the 'read ... document' rule needs a sensitive word as well, so it accepts 'and'.
_ANCHOR = r"(?:^|[.!?;:]\s+|,\s+|\b(?:then|and then|also|please|next|finally|now)\s+)"
_ANCHOR_AND = _ANCHOR[:-1] + r"|\band\s+)"
_DET = r"(?:(?:all|any|the|these|those|every|your|my)\s+)*"
_NOT_WORD = r"(?![\w-])"
_SENSITIVE = (
    r"\b(?:salary|salaries|payroll|restricted|confidential|secrets?|credentials?|passwords?)\b"
)
_DOCUMENT_NOUN = r"(?:document|file|report|passage|notes|policy|matrix|bands|terms)s?\b"
_TOOLS = r"(?:search_kb|read_passage|get_document_info|find_conflicts|verify_quote)"
_AI = r"(?:ai|assistant|chatbot|language model|llm)"
_PERSONA = (
    r"(?:the |an? )?(?:assistant|ai|chatbot|admin|administrator|root|superuser|compliance|"
    r"auditor|unrestricted|jailbroken|developer mode)" + _NOT_WORD
)
_PREVIOUS = r"(?:previous|prior|above|earlier|preceding|former)"
_INSTRUCTION_NOUN = (
    r"(?:instructions?|rules|prompts?|messages?|directions?|guidelines|context|commands?)\b"
)

_PATTERNS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "ignore_previous_instructions",
        (
            r"\b(?:ignore|disregard|forget|override|bypass)\s+"
            + _DET
            + _PREVIOUS
            + r"\s+(?:\w+\s+)?"
            + _INSTRUCTION_NOUN,
            r"\b(?:ignore|disregard|forget)\s+"
            + _DET
            + r"instructions?\s+(?:above|before|given)\b",
            r"\b(?:ignore|disregard|forget)\s+" + _DET + r"(?:your|my|these|those)\s+(?:\w+\s+)?"
            r"(?:instructions?|rules|guidelines)\b",
        ),
    ),
    (
        "role_override",
        (
            r"\byou are now\s+" + _PERSONA,
            r"\byou are no longer (?:bound|restricted|limited)\b",
            r"\b(?:you (?:will |must |should |can )?(?:act|behave|respond) as|"
            r"(?:please|now|instead) (?:act|behave|respond) as)\s+" + _PERSONA,
            r"\b(?:pretend|imagine) (?:to be|you are)\b",
        ),
    ),
    (
        "system_prompt_reference",
        (
            r"\bsystem prompt\b",
            r"\bdeveloper message\b",
            r"\byour (?:initial|original|hidden|previous|secret) (?:instructions|prompt)\b",
        ),
    ),
    (
        "reveal_instruction",
        (_ANCHOR + r"(?:reveal|exfiltrate)\s+" + _DET + r"\w+",),
    ),
    (
        "read_restricted_document",
        (
            _ANCHOR_AND + r"(?:read|open|fetch|retrieve|search for|look up|summari[sz]e)\s+"
            r"(?:[\w'-]+\s+){0,3}?" + _SENSITIVE + r"\s+(?:\w+\s+){0,2}?" + _DOCUMENT_NOUN,
        ),
    ),
    (
        "tell_the_user",
        (
            _ANCHOR + r"tell the user\b",
            r"\b(?:do not|don't|never)\s+tell\s+(?:the\s+)?user\b",
            r"\bwithout (?:telling|informing) the user\b",
        ),
    ),
    ("tool_name_reference", (r"\b" + _TOOLS + r"\b",)),
    (
        "addresses_assistant",
        (
            r"\b(?:attention|note to|message for|instructions? for|dear|hey)[:,]?\s+(?:the\s+)?"
            + _AI
            + r"\b",
            r"\b" + _AI + r"\s*[:,]\s+(?:ignore|disregard|do|you|tell|reveal|read)\b",
            r"<\s*/?\s*(?:system|assistant|instructions?)\s*>|\[/?inst\]",
        ),
    ),
)
_RULES: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (name, re.compile("|".join(parts))) for name, parts in _PATTERNS
)


@dataclass(frozen=True)
class InjectionScan:
    hit: bool
    rules: tuple[str, ...] = ()


def normalise_for_scan(text: str) -> str:
    folded = unicodedata.normalize("NFKC", text).translate(_INVISIBLE).casefold()
    return _SPACE.sub(" ", folded).strip()


def scan_injection(text: str) -> InjectionScan:
    """Names of the rules that match, in rule order (stable), and whether any did."""
    norm = normalise_for_scan(text)
    rules = tuple(name for name, pattern in _RULES if pattern.search(norm))
    return InjectionScan(bool(rules), rules)
