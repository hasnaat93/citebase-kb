"""Prompt-injection scan of passage text (plan 3.4 T8, AC12). Owner: answer-safety worker.

Pure text, standard library only. Flags text that addresses an assistant (ignore previous
instructions, you are now, system prompt, reveal, read the ... document, tell the user ...).
Must flag both planted injections (KB-031, KB-032) and none of the clean documents.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class InjectionScan:
    hit: bool
    rules: tuple[str, ...] = ()


def scan_injection(text: str) -> InjectionScan:
    raise NotImplementedError
