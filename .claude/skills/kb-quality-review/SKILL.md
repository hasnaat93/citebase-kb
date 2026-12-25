---
name: kb-quality-review
description: Review the knowledge base for conflicts, outdated documents, missing owners, and questions with weak retrieval; produce review suggestions only.
---

# Knowledge-base quality review

Use this when someone asks what is wrong or stale in the documents: conflicting figures, outdated
documents, documents with no owner, supersessions that were never declared, or questions the
search cannot answer well.

## Input

- `role`: one of `support`, `engineer`, `ops_manager`, `compliance`. Default `compliance`, which
  sees 30 of the 32 documents (not the two HR ones). A smaller role only reviews the documents that role can see.

## Steps

1. Pick an output folder outside the repository (for example the system temp folder).
   The command refuses to write into `corpus/`, `data/`, `traces/`, `evals/`, `src/`, `docs/`,
   `tests/` or `scripts/`.
2. Run the review from the repository root. It reads `data/index/<role>/`, `evals/questions.jsonl`
   and `corpus/facts.json`, and changes nothing:

   ```bash
   PYTHONPATH=src uv run --extra dev python -m citebase.quality --role compliance --markdown --out "<folder>/kb-review-compliance.md"
   ```

   For the raw data add `--json` (prints to the terminal) instead of `--markdown`.
3. Read the report and give the user its path and a short summary. Do not paste passages that the
   role cannot see into a reply for a different role.

## Output

A Markdown report with one section per finding type, each with document ids and evidence:

- Conflict candidates: two documents, their versions and owners, the passages and the values that differ.
- Outdated documents: documents that ended before 2026-01-01, the corpus snapshot date.
- Documents with no owner.
- Superseded documents still linked: the replacement, how the link was found, and whether the old document still labels itself current.
- Undeclared supersessions found by rule: same family, higher version, neither control block says so.
- Questions with weak retrieval: the gold fact that is not in the top 5, and what the search returned instead.

## Limits

- Suggestions only. Never edit `corpus/`, `data/index/` or a document because of this report. The
  owner of each document decides, and the index is rebuilt from the corpus by its script.
- Conflict candidates are heuristic: similar passages with different numbers or dates. A pair can be
  a false alarm, and a real conflict can be missed.
- Weak retrieval searches each question once with the role's default search, even when the question
  was written for another role. It measures the search, not the documents.
