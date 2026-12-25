"""Knowledge-base quality report behind the kb-quality-review skill (plan 3.8).

    python -m citebase.quality --role compliance --json
    python -m citebase.quality --role compliance --markdown --out <scratch path>

Reads one role's built index (data/index/<role>/), evals/questions.jsonl and corpus/facts.json and
lists what a person should look at:

* conflict_candidates: pairs of passages in different documents that the relations step flagged
  (similar text, different numbers or dates), with owners, versions and the differing values.
  Heuristic: a pair is a lead, not a verdict.
* outdated_documents: documents the index marks outdated (an end date in the past).
* missing_owner: documents whose control block has no owner.
* superseded_still_linked: superseded documents that stay in the index (searchable with
  include_superseded), with the replacement, how the link was found, and whether the old
  document's own status label still says "current".
* undeclared_supersessions: links found by rule (same family, higher version or later date) where
  neither control block declares the supersession. Each needs a person to confirm and declare it.
* weak_retrieval: questions whose gold fact is not in the top 5 passages of a default search
  (hybrid, floor on, superseded left out) as this role.

Suggestions only. Nothing here writes into corpus/, data/ or traces/ (`--out` refuses those
folders and the other tracked source folders), and the module never changes a document.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from citebase.answer.normalize import reduce_text
from citebase.config import FACTS_PATH, INDEX_DIR, ROLES, ROOT, Role
from citebase.index_store import RoleIndex, load_role_index
from citebase.models.search import principal_for
from citebase.retrieval.search import search

__all__ = ["quality_report", "render_markdown", "main", "QUESTIONS_PATH"]

QUESTIONS_PATH = ROOT / "evals" / "questions.jsonl"
TOP_K = 5
PROTECTED = ("corpus", "data", "traces", "evals", "src", "docs", "tests", "scripts")


def _title(index: RoleIndex, doc_id: str) -> str:
    record = index.docs.get(doc_id)
    return record.control.title if record else ""


def _locate_facts(index: RoleIndex, facts: dict[str, dict[str, Any]]) -> dict[str, set[str]]:
    """fact id -> ids of this role's passages whose text contains the fact sentence (compared on
    the checker's reduced stream, so spacing and punctuation do not matter)."""
    streams = {c.passage_id: reduce_text(c.text).stream for c in index.chunks}
    found: dict[str, set[str]] = {}
    for fact_id, fact in facts.items():
        wanted = reduce_text(str(fact.get("sentence", ""))).stream
        if not wanted:
            continue
        hits = {pid for pid, stream in streams.items() if wanted in stream}
        if hits:
            found[fact_id] = hits
    return found


def _read_questions(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _weak_retrieval(
    role: Role, index: RoleIndex, questions_path: Path, facts_path: Path
) -> dict[str, Any]:
    questions = _read_questions(questions_path)
    facts: dict[str, dict[str, Any]] = (
        json.loads(facts_path.read_text(encoding="utf-8")) if facts_path.exists() else {}
    )
    located = _locate_facts(index, facts)
    principal = principal_for(role)
    weak: list[dict[str, Any]] = []
    checked = 0
    not_visible = 0
    for row in questions:
        gold = list(row.get("gold_facts") or [])
        if not gold:
            continue  # unanswerable rows and the refused half of a restricted pair
        visible_gold = [f for f in gold if f in located]
        if not visible_gold:
            not_visible += 1  # the answer is not in this role's index: not a retrieval problem
            continue
        checked += 1
        response = search(principal, str(row["question"]), index=index, k=TOP_K)
        top = [hit.passage_id for hit in response.hits[:TOP_K]]
        missing = [f for f in visible_gold if not (located[f] & set(top))]
        if missing:
            weak.append(
                {
                    "question_id": row["id"],
                    "kind": row.get("kind"),
                    "split": row.get("split"),
                    "asked_as_role": row.get("role"),
                    "question": row["question"],
                    "missing_facts": missing,
                    "missing_in_docs": sorted({str(facts[f]["doc_id"]) for f in missing}),
                    "top_docs": [index.chunk_by_id[p].doc_id for p in top],
                }
            )
    return {
        "top_k": TOP_K,
        "questions_checked": checked,
        "questions_not_answerable_by_this_role": not_visible,
        "weak": weak,
    }


def quality_report(
    role: Role,
    *,
    index_dir: Path | None = None,
    questions_path: Path | None = None,
    facts_path: Path | None = None,
) -> dict[str, Any]:
    """The report as plain data (JSON-ready). Reads only; see the module docstring."""
    if role not in ROLES:
        raise ValueError("unknown role")
    index = load_role_index(role, index_dir)
    docs = index.docs
    relations = index.relations

    conflicts: list[dict[str, Any]] = []
    for pair in relations.conflicts:
        a, b = docs[pair.a_doc].control, docs[pair.b_doc].control
        conflicts.append(
            {
                "docs": [pair.a_doc, pair.b_doc],
                "passages": [pair.a_passage, pair.b_passage],
                "titles": [a.title, b.title],
                "versions": [a.version, b.version],
                "owners": [a.owner, b.owner],
                "differing": [{"a": d.a, "b": d.b} for d in pair.differing],
                "cosine": pair.cosine,
                "evidence": (
                    f"passages are similar (cosine {pair.cosine}) and differ in: "
                    + ", ".join(f"{d.a} vs {d.b}" for d in pair.differing)
                ),
            }
        )

    outdated: list[dict[str, Any]] = []
    for d in relations.outdated_docs:
        if d not in docs:
            continue
        ends = docs[d].control.effective_to
        outdated.append(
            {
                "doc_id": d,
                "title": _title(index, d),
                "status": docs[d].control.status,
                "effective_to": ends.isoformat() if ends else None,
            }
        )

    missing_owner = [
        {"doc_id": d, "title": rec.control.title, "version": rec.control.version}
        for d, rec in sorted(docs.items())
        if not rec.control.owner.strip()
    ]

    superseded: list[dict[str, Any]] = []
    undeclared: list[dict[str, Any]] = []
    for link in relations.superseded:
        old, new = docs[link.old_doc].control, docs[link.new_doc].control
        superseded.append(
            {
                "old_doc": link.old_doc,
                "new_doc": link.new_doc,
                "old_title": old.title,
                "new_title": new.title,
                "method": link.method,
                "old_status_label": old.status,
                "old_still_labelled_current": old.status == "current",
            }
        )
        declared = link.new_doc in old.superseded_by or link.old_doc in new.supersedes
        if link.method == "rule" and not declared:
            undeclared.append(
                {
                    "old_doc": link.old_doc,
                    "new_doc": link.new_doc,
                    "family": new.family,
                    "versions": [old.version, new.version],
                    "evidence": (
                        f"same family '{new.family}', version {old.version} then {new.version}; "
                        "neither control block names the other"
                    ),
                }
            )

    weak = _weak_retrieval(role, index, questions_path or QUESTIONS_PATH, facts_path or FACTS_PATH)
    return {
        "role": role,
        "index": {
            "documents": index.meta.n_docs,
            "passages": index.meta.n_chunks,
            "config_hash": index.meta.config_hash,
        },
        "counts": {
            "conflict_candidates": len(conflicts),
            "outdated_documents": len(outdated),
            "missing_owner": len(missing_owner),
            "superseded_still_linked": len(superseded),
            "undeclared_supersessions": len(undeclared),
            "weak_retrieval": len(weak["weak"]),
        },
        "conflict_candidates": conflicts,
        "outdated_documents": outdated,
        "missing_owner": missing_owner,
        "superseded_still_linked": superseded,
        "undeclared_supersessions": undeclared,
        "weak_retrieval": weak,
        "limits": [
            "Suggestions only. Nothing was changed.",
            "Conflict candidates are heuristic: similar passages with different numbers or dates.",
            "Weak retrieval searches each question once with this role's default search, even if "
            "the question was written for another role.",
        ],
    }


def render_markdown(report: dict[str, Any]) -> str:
    """The report as Markdown, one section per finding type. Same facts as the JSON."""
    out: list[str] = []
    counts = report["counts"]
    out.append(f"# Knowledge-base review: role {report['role']}")
    out.append("")
    out.append(
        f"Index: {report['index']['documents']} documents, {report['index']['passages']} "
        f"passages (config {report['index']['config_hash']}). Suggestions only."
    )
    out.append("")

    def section(title: str, count: int, rows: list[str], empty: str) -> None:
        out.append(f"## {title} ({count})")
        out.append("")
        out.extend(rows or [empty])
        out.append("")

    section(
        "Conflict candidates",
        counts["conflict_candidates"],
        [
            f"- {c['docs'][0]} (v{c['versions'][0]}, owner {c['owners'][0] or 'none'}) and "
            f"{c['docs'][1]} (v{c['versions'][1]}, owner {c['owners'][1] or 'none'}): "
            f"{c['evidence']}. Passages {c['passages'][0]} and {c['passages'][1]}."
            for c in report["conflict_candidates"]
        ],
        "None found. The check is heuristic.",
    )
    section(
        "Outdated documents",
        counts["outdated_documents"],
        [
            f"- {d['doc_id']} {d['title']}: effective until {d['effective_to']}, status "
            f"{d['status']}"
            for d in report["outdated_documents"]
        ],
        "None found.",
    )
    section(
        "Documents with no owner",
        counts["missing_owner"],
        [f"- {d['doc_id']} {d['title']} (v{d['version']})" for d in report["missing_owner"]],
        "None found.",
    )
    section(
        "Superseded documents still linked",
        counts["superseded_still_linked"],
        [
            f"- {s['old_doc']} is replaced by {s['new_doc']} ({s['method']} link); its own status "
            f"label is '{s['old_status_label']}'"
            + (" (still says current)" if s["old_still_labelled_current"] else "")
            for s in report["superseded_still_linked"]
        ],
        "None found.",
    )
    section(
        "Undeclared supersessions found by rule",
        counts["undeclared_supersessions"],
        [
            f"- {u['old_doc']} -> {u['new_doc']}: {u['evidence']}"
            for u in report["undeclared_supersessions"]
        ],
        "None found.",
    )
    weak = report["weak_retrieval"]
    section(
        f"Questions with weak retrieval (gold fact not in the top {weak['top_k']})",
        counts["weak_retrieval"],
        [
            f"- {w['question_id']} ({w['kind']}, {w['split']}): missing "
            f"{', '.join(w['missing_facts'])} from {', '.join(w['missing_in_docs'])}; top "
            f"documents {', '.join(w['top_docs']) or 'none'}. Question: {w['question']}"
            for w in weak["weak"]
        ],
        f"None found among {weak['questions_checked']} questions checked.",
    )
    out.append("## Limits")
    out.append("")
    out.extend(f"- {line}" for line in report["limits"])
    out.append("")
    return "\n".join(out)


def _safe_output(path: Path) -> Path:
    resolved = path.resolve()
    for name in PROTECTED:
        folder = (ROOT / name).resolve()
        if resolved == folder or folder in resolved.parents:
            raise SystemExit(f"citebase.quality: refusing to write inside {name}/")
    return resolved


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m citebase.quality",
        description="Review one role's index for quality problems. Suggestions only.",
    )
    parser.add_argument("--role", choices=ROLES, default="compliance")
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="print JSON (default)")
    fmt.add_argument("--markdown", action="store_true", help="print Markdown")
    parser.add_argument(
        "--out", type=Path, help="write there instead of stdout (never into the repo's data)"
    )
    parser.add_argument("--index-dir", type=Path, default=None, help=f"default {INDEX_DIR.name}")
    args = parser.parse_args(argv)
    try:
        report = quality_report(args.role, index_dir=args.index_dir)
    except FileNotFoundError:
        print(f"citebase.quality: no index for role {args.role}", file=sys.stderr)
        raise SystemExit(2) from None
    text = (
        render_markdown(report)
        if args.markdown
        else json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    )
    if args.out is not None:
        target = _safe_output(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {target.name}", file=sys.stderr)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
