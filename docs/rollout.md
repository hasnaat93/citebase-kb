# Pilot plan

A short plan for a first pilot at Kestrel Cold Logistics (an invented company). Nothing here has been run.

## Scope

- One team: support. One role, read-only. No uploads and no write tools.
- The documents of that team's role only, plus the public ones. Documents are indexed from a copy of the drive, rebuilt on a schedule with `python scripts/build_index.py --calibrate`. Deleting a document and rebuilding removes it for every role (`tests/integration/test_refresh.py`).
- The search page and the read-only MCP server. No hosted agent.

## Before the pilot starts

1. Pick 50 real support questions with a known good source, and split them into dev and test as `evals/questions.jsonl` does. Do not tune on the test half.
2. Record the three baseline measurements from `docs/brief.md` without the tool: time to a sourced answer for 20 questions, the wrong-version rate on a sample, and the restricted-document count.
3. Check that each document has an owner. The quality report lists the ones that do not.
4. Read the access list of every document with a person who owns it. The index is only as good as the access groups it is built from.

## During the pilot

- Weekly review of the quality report (`python -m citebase.quality --role compliance --markdown --out <folder>`, or the `kb-quality-review` skill). It lists conflict candidates, outdated documents, missing owners, undeclared supersessions and questions with weak retrieval. The report only suggests; a person edits the documents.
- Weekly look at questions that got "not found in the documents searched", to see whether the documents are missing or the search is.
- The access log is checked for restricted documents shown to the support role. The expected count is zero.
- Re-run the retrieval and checker evals after every index rebuild.

## Rollback

Turn the index off. The page and the MCP server read only the committed role indexes, so removing the index folder or the page stops the pilot and changes nothing else. People go back to the shared drive. No source document is modified at any point.

## Risks

| Risk | What reduces it |
|---|---|
| The tool gives a confident wrong answer | Every sentence needs a checked quote. The checker is lexical and does not catch a negation or a swapped subject, so the pilot keeps the sample audit of answers. |
| A restricted document is shown to the wrong role | Per-role indexes, the leakage tests, and the access-log count. The access groups themselves must be correct. |
| Retrieval misses paraphrased questions | The weekly list of "not found" questions. Vectors here are lexical, not neural. |
| Two current documents conflict and nobody fixes them | The conflict flag shows both with owners. Someone has to own resolution. |
| The conflict detector misses a pair | It finds paraphrase-near conflicts only. The report is a list of candidates, not a complete list. |
| Per-role indexes do not scale to many group combinations | Fine for four roles. For per-user permissions use the shared-index design in `docs/design.md`. |
| A model is added later and follows a planted instruction | Passages are wrapped as data, tools are read-only and the role is fixed outside the model. Review this again before any model is connected. |
