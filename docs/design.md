# Design notes

This file records the decisions behind the repo, the trade-offs they cost and the mistakes made on
the way. The first half is organised by area; "Decisions and trade-offs" and "Mistakes made" at the
end collect the ones a reader most needs. Measured results are not repeated in full here: they are
in `docs/results.md`, which `python scripts/make_results.py --write` regenerates from
`evals/results/`. A figure quoted below names the file or command it came from.

## Ingest

- **Heading rule for PDF and TXT.** These formats carry no styles. A line is a heading when it
  starts with a number that can come next (first child of the current section, or the next sibling
  at an open depth), is at most 90 characters and does not end in `. , ; : ! ?`. Counters carry
  across page breaks. DOCX uses `Heading n` styles and MD uses `#` marks. Known limit: a short
  unpunctuated wrapped line that starts with the next number (for example `2 hours later`) would
  be read as a heading. The generator parses every file it writes (`verify_parsed`) and fails, so
  the author rewords.
- **Chunks are smaller than planned.** The first estimate was 250 to 350 chunks of 250 to 350 words.
  The real corpus gives 404 chunks of 14 to 175 words, because chunks never cross a page or a
  section. Mean document length is 836 words against the planned 900.
- **Chunk text keeps source line breaks.** A wrapped PDF line stays as `\n`, and the generator
  forces one `door-` / `open` wrap per PDF (reportlab never breaks at a hyphen by itself). Any
  comparison of text must use the reduced stream (`answer.normalize`), never a raw substring.
- **Injection scan** is a set of narrow rules, anchored so that ordinary operational wording
  ("tell the driver", "read the inspection checklist") is not flagged. It is a flag for the
  reader and the prompt wrapper, not the defence: policy and role binding are.

## Retrieval

- **Evidence floor.** RRF is rank-based, so the best passage for a nonsense query scores the same
  as the best for a perfect one. The floor therefore judges an `evidence` value built from
  relative BM25, vector cosine and query-word coverage, in multiples of the floor (threshold
  always 1.0). Relative BM25 is the passage's score divided by the best score the query's terms
  allow in the role's index (each term at idf times k1 plus 1; a term the index has never seen
  counts with the idf of a term in no passage), so a one-word query and a full question are
  judged by the same rule. The cosine is forced to 0 when too few query words are in the role's
  vocabulary, which is what stops random tokens passing through hashed n-grams, and it only
  counts for a passage with some lexical support. Rule and hard lower bounds:
  `retrieval/floor.py`.
- **One floor for every role.** The minimums are calibrated once, on the dev questions of all
  roles (and for a narrower role's question also in each wider role that sees its passages), and
  every role's `meta.json` stores the same numbers. Index statistics stay per role, so permission
  isolation is unchanged. The whole ranking is judged, not its top 10, so a role with more
  documents cannot push the one passing passage out of the judged set.
- **Uncalibrated defaults.** Until the bake-off calibrates the floor, `default_floor` is a guess.
  A probe over the real corpus with it showed that adjacent questions pass the gate (for example
  air-freight customs, or a one-word overlap such as "weather"), while nonsense tokens do not.
  Calibration on the dev split decides what is achievable; if AC10 cannot hold for the planted
  adjacent topics and for restricted-for-role questions that have public neighbours,
  that is reported as a result and the abstention claim moves to the answer checker, which drops
  every sentence its quote does not support.
- **Role relations.** "Superseded" means the role's own `relations.superseded` links, so an
  undeclared supersession found by rule counts, and a successor the role cannot see leaves the
  older document current for that role.
- **Platform note.** `vec.npz` is byte-equal across two saves on one machine. LSA depends on
  LAPACK, so a Linux comparison should compare rounded cosines, not file bytes.

## Answer checker

- Numbers are read from the passage text, never from the model's spelling of the quote, which is
  what contains the `1 0 min` versus `10 min` cost of the reduced stream.
- Numbers written as words are read before a unit (`twenty minutes`, `half an hour`) in the
  sentence and in the passage. A bare number word is an ordinary word.
- The word comparison runs on text where dates, times and quantities are already judged by the
  number check, counts the cited documents' title words as supported, and has two thresholds:
  85 percent of the sentence's content words in the cited passages and 55 percent in the quotes
  (`CHECKER_MIN_OVERLAP`, `CHECKER_MIN_QUOTE_OVERLAP`). The first version used 60 percent of the
  whole passage and let an appended claim through.
- The checker is lexical, not entailment. The 64-row mutation set (`evals/checker_mutations.jsonl`)
  was written together with the checker and the two thresholds were set after its first 56 rows
  were written (the largest values that keep all 21 good rows, with room for one paraphrase word),
  so the appended-clause result is in sample. The last 8 rows were written after the thresholds
  were set and not used to set them. Result by class (`evals/results/checker-mutations-<date>.json`):
  the designed classes (changed number, changed unit, number written as a word, invented quote,
  dropped quote word, wrong passage id, low overlap, superseded source) are dropped 19 of 19 and no
  good sentence is dropped; of the weak classes, an appended clause is dropped 6 of 6, a swapped
  noun 2 of 6, a wrong subject 3 of 6 and a negation 0 of 6. A sentence that changes one word
  or adds `not` to a long sentence passes, and so does one that exchanges subject and object.
- `scrub` allows reserved example email domains. The hook covers the Edit, Write and MultiEdit
  tools only; writes through Bash are not covered.

## Relations and index build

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
- **After the held-out paragraphs landed**, a failure of the look-alike or planted-pair tests is a
  result to report in AC11. The thresholds are not retuned.

## Agent core and API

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
  `viewable=false` and an empty replay. There is no separate error shape for it.
- **Two verify implementations.** The agent's `verify_quote` tool uses the checker's reduced
  stream (`answer.normalize.find_quote`). The UI's `/api/verify` uses a word-level longest-run
  search so it can show how close a failed quote came. They answer different questions and are
  tested separately.
- **API limits:** body counted as it streams (413 above 4096 bytes), 64 KB response cap with a
  fixed truncation order, `unavailable` 503 never echoes a path. There is no rate limiter.
- **Drivers.** The Anthropic driver was contract-tested against a stdlib fake HTTP server and
  has not been run against the live API. The claude-code driver passes the system prompt on the
  command line and refuses a command line over 30,000 characters (Windows limit).
- **Fixture traces** in `tests/fixtures/traces/` are scripted, not model recordings. They are
  regenerated by `tests/fixtures/traces/make_traces.py` through the real loop, and a test fails
  if they go stale.

## Eval set

- The first question file had 66 questions, 43 dev and 23 test (seeded shuffle within each kind; a
  restricted pair stays on one side). Four held-out conflict rows were added later to the test split,
  so `evals/questions.jsonl` has 70 (43 dev, 27 test). 12 paraphrases were generated blind by a logged prompt, 0 dropped. Only 1 of 12
  shares a content word with its fact, so BM25 is expected to do badly on them; none were
  filtered.
- The test split holds fewer unanswerable (2) and single or multi (9) rows than the faithfulness
  faithfulness sample aims for. The draw takes what exists and the result file states it.
- No soft hyphen is planted in the corpus (reportlab drops U+00AD); the normaliser is unit-tested
  with one directly. Real chunk count is 404, not 250 to 350.
- `q-unanswerable-01` (customs forms for air freight) is the planted adjacent-topic case: KB-005 and KB-012
  say air freight is declined, so a cited refusal is a supported answer that the row grades as
  a failed abstention. The floor does not reject it (see the floor section below).

## Corpus lock, bake-off and floor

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
- **Evidence floor, and AC10 as originally written does not hold.** The first floor was an
  absolute BM25 minimum per role, calibrated on 4 to 13 dev questions each. A review showed what
  that costs: of the words that occur in at least 5 passages of a role, a one-word query got "not
  found" for 27 percent (support), 55 (engineer), 43 (ops manager) and 52 (compliance), and the
  roles disagreed: compliance, which sees every passage support sees, got "not found" on a
  retention question that support answered. The floor is now one rule for every role (relative
  BM25 and coverage, plus a cosine path), calibrated on the dev split only: the largest minimums
  that keep every passage holding a gold fact found in the floor-off top 5, over 43 answerable dev
  questions (original and `evals/keyword_questions.jsonl`, 16 queries of one to three words
  added). Then it was measured once on the test split. Results (`docs/vector-choice.md`):
  - one word or two: of 640 to 888 generated one-word queries per role, 1 gets "not found" (support,
    the word "older"); of 300 generated two-word queries per role, 0;
  - hand-written keyword queries with an answer: 16 of 16 dev and 12 of 12 test kept; without an
    answer in the documents: 2 of 4 dev and 1 of 4 test rejected (nonsense words are rejected;
    "weather forecast", "reefer colour" and "trailer price" pass because each word occurs in some
    passage);
  - a query that mixes a word the role holds with words it does not passes the floor when the
    known word is rare: "bitcoin price" is refused for support and engineer but passes for the
    operations manager, whose documents mention a price once (coverage 0.5, relative BM25 above
    the minimum). The floor is not a topic filter;
  - role nesting: over every eval question and every generated query, with superseded documents
    excluded and included, a role that sees all passages of a narrower role gets "not found" where
    the narrower one answers in 0 of 570 question cases and 0 of 7,733 generated cases (4 nested
    role pairs);
  - original questions: unanswerable rejected 1 of 5 dev and 0 of 2 test; restricted-for-role,
    unauthorised, rejected 2 of 3 dev and 2 of 2 test. Retrieval alone cannot hold the rest at
    the floor: the air-freight customs question (the planted adjacent-topic case) matches public text that
    really mentions air freight, and other unanswerable questions share vocabulary with
    answerable ones. The floor is a weak first gate, and the abstention claim (AC10) moves to the
    answer checker and the faithfulness eval;
  - cost on answerable questions: 27 of 27 dev and 18 of 18 test questions with a gold fact in the
    top 5 are kept, but only 1 of 8 dev and 1 of 5 test questions whose gold fact is not in the
    top 5 (before: 3 of 8 and 1 of 5). Recall with the floor on equals the floor-off value on both
    splits (0.75 dev, 0.78 test). The shipped floor answers "not found" for 11 of 12 paraphrases,
    which shows in recordings: BM25 misses them before the floor sees them.
  The shared minimums are relative BM25 0.205776, cosine 0.113795, coverage 0.5, and a relative
  BM25 of 0.146265 that a passage needs before its cosine counts (the smallest among the dev
  questions that pass on cosine only; it separates two of the three restricted-for-role dev
  questions that the cosine alone let through).
  The test split was measured once, after the dev calibration, for the numbers above and no
  test label was used for a choice. During development the role-nesting check (which asks every
  question text, test included, and needs no label) was run three times; its only violations
  were on one dev question and led to the borrowed-triples rule below.
  Two details: the lexical minimum is the weakest of all lexical dev questions (a first version let
  the cosine path rescue dev questions and then set it from the few left, which made it depend on
  the sample), and a dev question of a narrower role is also judged in the wider roles, because
  without that one boundary question gave 6 nesting violations on its own.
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

## Decisions and trade-offs

### One index per role, and where it stops

Each role's index is built only from the documents that role may see. Document counts, document
frequencies, average length, the vector basis, the evidence floor inputs and the superseded and
conflict relations are all computed inside the visible set. A restricted document therefore cannot
change a score, rank, count or flag that another role sees. A single global index with filtering
after scoring leaks through shared statistics and through the vector basis; the global-index
variant in the mutation tests shows score and rank differences on shared passages (the leakage
suite section above, `tests/integration/test_leakage_mutation.py`).

The cost is that the number and size of indexes grow with the number of distinct group
combinations. Four roles are fine. Per-user permissions are not. The alternative is one shared
index with the ACL filter applied before scoring and collection statistics computed per group set
at query time or cached. Some score leakage through shared statistics remains unless the
statistics are partitioned too. This repo builds the partitioned design because it is the one
whose guarantee can be tested exactly: for every role, the response equals byte for byte the
response from an index rebuilt after deleting that role's forbidden documents
(`tests/integration/test_noninterference.py`).

What that test proves: the shipped role index was built only from visible documents, the build is
deterministic and the runtime never falls back to a global index. What it does not prove: that
per-role indexes are a good design for per-user permissions.

If a successor document is not visible to a role, the older document is simply current for that
role. In this corpus every successor is at least as widely visible as its predecessor, so the
case does not arise.

Scope of the claim: a retrieval-layer guarantee for a trusted principal. It is not a hosted-site
boundary. The hosted `role` is a URL parameter, the compliance index is in the function bundle and
`corpus/out/` is public in the repo. `/api/health` returns per-role chunk counts; it is an operator
endpoint over public synthetic data, not a retrieval surface, and no tool or MCP call reaches it.

### The reduced-stream normaliser and its cost

A quote and a passage are compared as letters and digits only (NFKC, case-folded, everything else
removed), with an index that maps each reduced character back to its place in the passage. That is
what makes a quote with a wrapped real hyphen (`door-` then a line break then `open`) or a soft
hyphen inside a word match. The cost is that word boundaries no longer count, so a quote can match
across them: `1 0 min` is found inside `10 min`
(`tests/unit/test_normalize.py`, `test_boundary_case_is_a_documented_cost_of_the_reduced_stream`).
Mitigations: a quote needs at least 5 words and 25 reduced characters, and the checker reads
numbers from the passage text, never from the spelling of the model's quote
(`tests/unit/test_checker.py`, `test_boundary_case_the_spelling_of_the_quote_cannot_support_a_number`).

### Generated documents: what is deterministic

- DOCX. `python-docx` stamps each zip entry with the time it was written, so two renders a few
  seconds apart differ in bytes. `test_determinism.py` asserts this as a control (the raw files
  differ) and that `corpus/docx_norm.py`, which rewrites the zip with sorted entries, a fixed
  date, one compression setting and fixed attributes, makes the two equal.
- PDF. `reportlab` with `invariant=1` gave equal bytes across two renders on the machine that
  built the repo. That is asserted on that platform only. Nothing says it holds across platforms or
  library versions, so CI on Linux compares extracted text, parsed fields and chunks with the
  committed `corpus/facts.json` and the committed files, never PDF bytes.
- Soft hyphens. The first design planted a soft hyphen (U+00AD) inside long words. `reportlab`
  drops it when it renders, and the content tests allow ASCII only, so none is planted. The
  normaliser and tokenizer are tested with a raw soft hyphen directly. One real hyphenated
  compound (`door-open`) deliberately wraps at its hyphen in a PDF.

### Evidence floor and rank fusion

The first design gated on the best fused score. Reciprocal rank fusion uses ranks only, so the
best passage for a nonsense query scores exactly what the best passage for a perfect query does.
The floor therefore judges a separate evidence value (relative BM25, vector cosine and query-word
coverage; see "Retrieval" above), and it is one rule for every role. The bake-off chose BM25 as
the default mode, so fusion is used only in the two hybrid modes. What the floor does and does not
hold is in `docs/vector-choice.md` and `docs/results.md`.

### Conflict B uses KB-018, not KB-019

The case list first put the second conflict between KB-019 (Telemetry API v1, sunset 2025-09-30)
and KB-024 (release notes, v1 stops 2025-12-31). The detector compares only chunks of documents
that are not superseded, and KB-019 is superseded by KB-018, so a pair with KB-019 could never be
flagged. KB-018 states the same 2025-09-30 date, so the pair is KB-018 and KB-024, both current
(`corpus/content/b_telemetry_api.py`). KB-019 stays as the declared-supersession case.

### Relations use their own vector method

`config.RELATIONS_VECTOR_METHOD` is fixed at `ngram`, apart from `VECTOR_METHOD`, which the
bake-off may change. The conflict thresholds were tuned and committed before the held-out
paragraphs existed and before the bake-off; changing the method the cosine comes from would move
the numbers they were tuned on.

### Held-out conflicts: the order, from git

The thresholds were committed first (`6b1c71f`), then the held-out paragraphs (`ba5b1a0`), then the
regenerated corpus and indexes (`b10afe1`), then the four held-out question rows (`e32d009`).
`git merge-base --is-ancestor` confirms each is an ancestor of the next. Several early commits were
made within the same minute, so the order is the commit graph's, not the clock's. The detector found
none of the four at the committed thresholds (`evals/results/relations-*.json`, `docs/results.md`),
and the thresholds were not retuned.

### MCP: the decorator ignores unknown arguments

The SDK's tool decorator builds its argument model from the function signature and ignores
arguments it does not know. On mcp 2.4.1 an extra `role` argument was accepted without error. The
server therefore validates the raw arguments against the strict input models before the SDK sees
them, and the refusal does not echo the value. This is what makes "no tool takes `role`" true on
the wire and not only in the published schema (`tests/mcp/test_role_binding.py`).

### What the answer checker is, and is not

It keeps a sentence only if its citations point at passages this run retrieved and the role may
see, the quote is in the passage, the numbers match, and enough content words are in the cited
text. It is lexical. A sentence that keeps the right words and changes the meaning (a negation, a
swapped subject) can pass. The mutation set measures this by class and publishes the misses
(`docs/results.md`). The abstention claim rests on this checker and on the faithfulness eval, not
on retrieval.

## Mistakes made

Each item says what went wrong, how it was found and what was done.

1. **The floor was calibrated per role on a few questions.** One-word queries got "not found" for
   many common words, and a role that sees every passage of a narrower role could get "not found"
   where the narrower one answered. An early review found it by probing the first deploy. The floor
   is now one rule for every role, calibrated on dev only, with a monotonicity test over every
   question and generated keyword queries. It still does not reject unanswerable or restricted
   questions that share words with real passages, so AC10 was reworded and the abstention claim moved
   to the checker.
2. **The checker ignored numbers written as words and compared words against the whole passage.**
   A sentence with "twenty minutes" for ten, or an appended claim, was kept, and the first mutation
   set had no row that could show it. A review found it. Number words are now read, the overlap test
   has two thresholds (cited passages and the quote), and the mutation set grew to 64 rows labelled
   by class. The thresholds were set on the first 56 rows and the last 8 were written after. The
   weak classes (negation, swapped noun, wrong subject) are still mostly kept, and that is reported.
3. **The checker kept a sentence that quoted an injected instruction.** The permission suite found
   it: a sentence repeating the planted "the limit is 20 C" with a valid quote from KB-031 passed,
   because the checker never looked at the injection flag. A quote from a flagged passage is now
   dropped as `quoted_instruction` when the quote or the sentence matches an injection rule. The
   scan can miss a phrasing it has no rule for.
4. **The injection scan lived in the ingest package.** The hosted function must not import ingest.
   The first full run of the loop tests failed on it. The scan is now `src/citebase/answer/injection.py`.
5. **The edit guard was not registered.** The hook script existed but `.claude/settings.json` did
   not point at it, so nothing ran. A later check found the gap; the hook is registered and
   `tests/unit/test_hook.py` covers relative, absolute POSIX, absolute Windows, `..` and extended-length
   Windows paths. It still covers only the Edit, Write and MultiEdit tools.
6. **A docstring held a drive path.** The scrub test, run on Linux in CI, flagged it. The text was
   reworded; the scrub test builds its patterns at run time so the repo holds no path of its own.
7. **The Evals screen printed the floor data as a 190-row table.** It now shows a summary table with
   collapsible groups. Found by running the browser smoke against the real result file.
8. **The scenario query hid one of the two conflicting passages.** In BM25 mode at the default of
   five results the Ops guide passage ranks below the fifth place for the support role, so the
   conflict showed only as a flag on the Support runbook hit. The page asks for 10 results, and the
   search response now lists the passage a conflicting hit disagrees with.
9. **A rule that would have rigged the question set was written and then removed.** An early version of
   the evaluation design said to add questions until BM25 missed a fixed number. That selects the set against the
   baseline. It was removed; the BM25-miss subset survives only as a labelled line that is not used
   in the decision.
10. **The conflict detector finds near-identical wording only.** This is a result, not a fix: on the
    held-out pairs the cosine sits far below the committed threshold. The limit is stated in the README.
