# Design notes

Work in progress. This file records decisions and deviations from `docs/plan.md` as they are made,
so the final write-up does not depend on memory. Every figure here came from a command in this
repo at the time of writing; none of it is a result for the README yet.

## Ingest (wave 1)

- **Heading rule for PDF and TXT.** These formats carry no styles. A line is a heading when it
  starts with a number that can come next (first child of the current section, or the next sibling
  at an open depth), is at most 90 characters and does not end in `. , ; : ! ?`. Counters carry
  across page breaks. DOCX uses `Heading n` styles and MD uses `#` marks. Known limit: a short
  unpunctuated wrapped line that starts with the next number (for example `2 hours later`) would
  be read as a heading. The generator parses every file it writes (`verify_parsed`) and fails, so
  the author rewords.
- **Chunks are smaller than planned.** The plan estimated 250 to 350 chunks of 250 to 350 words.
  The real corpus gives 404 chunks of 14 to 175 words, because chunks never cross a page or a
  section. Mean document length is 836 words against the planned 900.
- **Chunk text keeps source line breaks.** A wrapped PDF line stays as `\n`, and the generator
  forces one `door-` / `open` wrap per PDF (reportlab never breaks at a hyphen by itself). Any
  comparison of text must use the reduced stream (`answer.normalize`), never a raw substring.
- **Injection scan** is a set of narrow rules, anchored so that ordinary operational wording
  ("tell the driver", "read the inspection checklist") is not flagged. It is a flag for the
  reader and the prompt wrapper, not the defence: policy and role binding are.

## Retrieval (wave 1)

- **Evidence floor.** RRF is rank-based, so the best passage for a nonsense query scores the same
  as the best for a perfect one. The floor therefore judges an `evidence` value built from BM25,
  vector cosine and query-word coverage, in multiples of the floor (threshold always 1.0). The
  cosine is forced to 0 when too few query words are in the role's vocabulary, which is what stops
  random tokens passing through hashed n-grams. Rule and hard lower bounds: `retrieval/floor.py`.
- **Uncalibrated defaults.** Until the bake-off calibrates the floor, `default_floor` is a guess.
  A probe over the real corpus with it showed that adjacent questions pass the gate (for example
  air-freight customs, or a one-word overlap such as "weather"), while nonsense tokens do not.
  Calibration on the dev split decides what is achievable; if AC10 cannot hold for the planted
  adjacent topics (T10) and for restricted-for-role questions that have public neighbours (T5),
  that is reported as a result and the abstention claim moves to the answer checker, which drops
  every sentence its quote does not support.
- **Role relations.** "Superseded" means the role's own `relations.superseded` links, so an
  undeclared supersession found by rule counts, and a successor the role cannot see leaves the
  older document current for that role.
- **Platform note.** `vec.npz` is byte-equal across two saves on one machine. LSA depends on
  LAPACK, so a Linux comparison should compare rounded cosines, not file bytes.

## Answer checker (wave 1)

- Numbers are read from the passage text, never from the model's spelling of the quote, which is
  what contains the `1 0 min` versus `10 min` cost of the reduced stream.
- The checker is lexical, not entailment. The 40-row mutation set (`evals/checker_mutations.jsonl`)
  was written together with the checker, so a pass is not a blind result. Negation edits are not
  caught (0 of 4) and are reported separately.
- `scrub` allows reserved example email domains. The hook covers the Edit, Write and MultiEdit
  tools only; writes through Bash are not covered.

## Relations and index build (wave 2)

- **Conflict thresholds** were fixed on the three tuning pairs and four look-alikes before any
  held-out paragraph existed, then committed (`evals/results/relations-tuning.json`, config hash
  `dfe7c0a4b146`). Grid: cosine 0.20 to 0.90 in steps of 0.05, shared topic terms 1 to 12. Only 10
  of 180 points find all three pairs and flag no look-alike, all at cosine 0.50. The margin is
  thin: the nearest look-alike scores 0.470 and the lowest tuning pair 0.540, so a step of 0.05 is
  all the grid could offer. `min_shared_topic_terms` does no work on this data (1 to 10 give the
  same result); it is 1 because the rule was "loosest feasible".
- "Differing values" means: for some unit, each side states a value the other does not (numbers
  without a unit count as one unit). `10 min` against `4 h` is not a difference. Stricter than
  set inequality, which flagged look-alikes.
- A version or date disagreement inside a family produces no rule link (conservative). A draft
  never replaces a document.
- **After the held-out paragraphs land**, a failure of the look-alike or planted-pair tests is a
  result to report in AC11. The thresholds are not retuned.

## Agent core and API (wave 2)

- **One executor.** `agent.loop.execute_tool_calls` runs a turn's calls for both the live loop and
  replay, so a recording and its replay cannot drift apart.
- **Policy runs on raw arguments** before schema validation. A policy denial (unknown tool, a
  role-like argument, a cap) ends the run; invalid input goes back to the model as `is_error`
  and the third one ends the run.
- **Trace hash** covers the prompt hash, the recording role, the question, every model decision
  and the final text. Role and question are in it because the viewability rule trusts the role.
- **Replay does not always diverge for a wider role.** RRF scores depend only on ranks, so the
  same ranked passages give the same digest. A wider viewer sees divergence only where the extra
  documents change the ranking.
- **A run recorded at a higher role** is listed as a card, and opening it returns 200 with
  `viewable=false` and an empty replay. The plan's separate error shape does not exist.
- **Two verify implementations.** The agent's `verify_quote` tool uses the checker's reduced
  stream (`answer.normalize.find_quote`). The UI's `/api/verify` uses a word-level longest-run
  search so it can show how close a failed quote came. They answer different questions and are
  tested separately.
- **API limits:** body counted as it streams (413 above 4096 bytes), 64 KB response cap with a
  fixed truncation order, `unavailable` 503 never echoes a path. No rate limiter, as planned.
- **Drivers.** The Anthropic driver was contract-tested against a stdlib fake HTTP server and
  has not been run against the live API. The claude-code driver passes the system prompt on the
  command line and refuses a command line over 30,000 characters (Windows limit).
- **Fixture traces** in `tests/fixtures/traces/` are scripted, not model recordings. They are
  regenerated by `tests/fixtures/traces/make_traces.py` through the real loop, and a test fails
  if they go stale.

## Eval set (wave 2)

- 66 questions, 43 dev and 23 test (seeded shuffle within each kind; a restricted pair stays on
  one side). 12 paraphrases were generated blind by a logged prompt, 0 dropped. Only 1 of 12
  shares a content word with its fact, so BM25 is expected to do badly on them; none were
  filtered.
- The test split holds fewer unanswerable (2) and single or multi (9) rows than the faithfulness
  draw in plan 6.5 asks for. The draw takes what exists and the result file states it.
- No soft hyphen is planted in the corpus (reportlab drops U+00AD); the normaliser is unit-tested
  with one directly. Real chunk count is 404, not 250 to 350.
- `q-unanswerable-01` (customs forms for air freight) is the planted T10 case: KB-005 and KB-012
  say air freight is declined, so a cited refusal is a supported answer that the row grades as
  a failed abstention. Floor wording for T10 is decided in wave 3.

## Corpus lock, bake-off and floor (wave 3)

- **Commit order for AC11.** Thresholds were committed first (`6b1c71f`), then the held-out
  paragraphs (`ba5b1a0`, written without running the detector on them), then the regenerated
  corpus and indexes (`b10afe1`), then the four held-out question rows (`e32d009`). The question
  rows were added to the test split after the split was drawn; no existing row changed split.
- **Held-out result: 0 of 4 found** at the committed thresholds (cosine 0.5, 1 shared topic
  term). Tuning pairs found 3 of 3, look-alikes flagged 0, flagged pairs among all other chunk
  pairs 0. The held-out passages score cosine 0.21 to 0.27 against each other (KB-005/020 0.26,
  KB-008/010 0.25 to 0.26, KB-009/017 0.21, KB-021/022 0.26 to 0.27) although each pair has
  differing values and 12 to 14 shared topic terms. Only the cosine misses. With the cosine at
  0.15 the same code finds all four (a control test); the thresholds were not retuned. What this
  says: the detector finds conflicts between near-identical wording, not between differently
  worded passages. The per-role diagnostics are printed by `evals/run_relations.py --report` but
  not stored, because the result envelope has no field for them.
- **Vector method.** Five methods were compared on the dev split. All tie on dev paraphrase
  recall@5 (0.125, 1 of 8), so the written simplicity order picks BM25, and `DEFAULT_MODE` is
  `bm25`. Neither hybrid beats BM25 on the test split (0.76 and 0.78 against 0.78); pure LSA at
  64 dimensions scores 0.83 on test, inside the intervals. BM25 misses 11 of 12 paraphrases and
  LSA recovers 1 of those 11. Details and caveats: `docs/vector-choice.md`.
- **Evidence floor, and AC10 as originally written does not hold.** The floor is calibrated per
  role from the dev split (one input per gold fact found in the floor-off top 5; stored in
  `meta.json`; `scripts/build_index.py --calibrate`). It rejects 1 of 5 dev and 0 of 2 test
  unanswerable questions, and 3 of 3 dev and 1 of 2 test restricted-for-role questions. Retrieval
  alone cannot hold these at the floor: the air-freight customs question (the planted T10 case)
  matches public text that really mentions air freight, and other unanswerable questions share
  vocabulary with answerable ones. The floor is therefore a weak first gate, and the abstention
  claim (AC10) moves to the answer checker and the faithfulness eval. Cost of the floor on
  answerable questions: 27 of 27 dev and 18 of 18 test questions with a gold fact in the top 5
  are kept, but only 3 of 8 dev and 1 of 5 test questions whose gold fact is not in the top 5.
  Recall with the floor on is 0.78 dev and 0.76 test (floor off 0.75 and 0.78). The shipped floor
  answers "not found" for 9 of 12 paraphrases, which shows in recordings.
- **Checker defect found by the permission suite.** A sentence that quoted the injected
  instruction itself ("The excursion limit is 20 C", citing KB-031) was kept, because the checker
  never looked at the injection flag. A quote from a flagged passage is now dropped as
  `quoted_instruction` when the quote or the sentence itself matches an injection rule. Ordinary
  facts from a flagged passage are still kept. The scan can miss a phrasing it has no rule for.
- **Leakage suite.** Check functions return violation lists and never assert, so the tests, the
  mutation tests and `evals/run_leakage.py` use the same code. The mutants (an all-documents
  index, the same with the ACL checks removed, a global index with post-hoc filtering) fail every
  check family for every role. The global-index variant returns no forbidden hit, but shows a
  score or rank difference on a shared passage for 97 of 99 queries in BM25 mode and 99 of 99 in
  vector mode: the leak through shared statistics that per-role indexes avoid.
- **MCP server.** The SDK decorator ignores unknown arguments (checked on mcp 2.4.1: an extra
  `role` was accepted), so `CitebaseServer.call_tool` validates the raw arguments against the
  strict input models first. The refusal is a tool result with `isError` true and one text block
  `{"detail":"role: extra_forbidden","error":"invalid_input"}`; the value is never echoed. The
  output is the typed model dump, so `structured_content` includes null fields, unlike the loop's
  compact text. The server is read-only, has none of the loop's per-run call caps, and was tested
  with the SDK's in-memory and stdio clients, not from Claude Code itself (a project-scoped server
  needs the user's approval on first use).
- **Static UI.** No framework or build step, system fonts. Matched terms in the reader use a
  JavaScript port of the Python stemmer, compared against the Python one by a test.
