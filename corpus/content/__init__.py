"""Content registry. Every module in this package that defines `DOCS: list[DocSpec]` is picked up
automatically (sorted by module name); `heldout.py` defines `ADDITIONS: list[Addition]` instead.

Module naming: content modules written in wave 1 are named `a_<topic>.py` (KB-001 to KB-016) and
`b_<topic>.py` (KB-017 to KB-032). A module may hold one or several documents.
"""

from __future__ import annotations

import dataclasses
import importlib
import pkgutil

from corpus.spec import Addition, Block, DocSpec, Heading


def _load() -> tuple[list[DocSpec], list[Addition]]:
    docs: list[DocSpec] = []
    additions: list[Addition] = []
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda i: i.name):
        mod = importlib.import_module(f"{__name__}.{info.name}")
        docs.extend(getattr(mod, "DOCS", []))
        additions.extend(getattr(mod, "ADDITIONS", []))
    return docs, additions


def _apply(spec: DocSpec, adds: list[Addition]) -> DocSpec:
    blocks: list[Block] = list(spec.blocks)
    for add in adds:
        if add.section_title:
            start = next(
                (
                    i
                    for i, b in enumerate(blocks)
                    if isinstance(b, Heading) and b.title == add.section_title
                ),
                None,
            )
            if start is None:
                raise ValueError(f"{add.doc_id}: no heading titled {add.section_title!r}")
            level = blocks[start].level  # type: ignore[union-attr]
            end = len(blocks)
            for j in range(start + 1, len(blocks)):
                b = blocks[j]
                if isinstance(b, Heading) and b.level <= level:
                    end = j
                    break
            blocks[end:end] = list(add.blocks)
        else:
            blocks.extend(add.blocks)
    return dataclasses.replace(spec, blocks=tuple(blocks))


def all_docs(with_heldout: bool = True) -> list[DocSpec]:
    """All DocSpecs sorted by doc id, held-out additions applied unless with_heldout is False."""
    docs, additions = _load()
    ids = [d.doc_id for d in docs]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate doc id in content modules")
    out = []
    for d in sorted(docs, key=lambda d: d.doc_id):
        adds = [a for a in additions if a.doc_id == d.doc_id] if with_heldout else []
        out.append(_apply(d, adds) if adds else d)
    return out
