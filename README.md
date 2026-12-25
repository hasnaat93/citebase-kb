# citebase-kb

Permission-aware, citation-checked search over an invented company's documents. Portfolio project by Hasnat Ahmed. All data is synthetic. The company, Kestrel Cold Logistics, is invented.

**Live demo: https://citebase-kb.vercel.app**

![The search screen: the same query shown to two roles, with the rank strip](docs/screenshot.png)

## The problem

Staff at a refrigerated freight carrier search a shared drive of PDFs, Word files and a wiki export. Old versions sit next to new ones. Two teams keep runbooks that disagree. Restricted files sit in the same drive as everything else. An AI search on top of that can give a confident answer from the wrong version, give no way to check it, or show an HR or audit file to the wrong person.

This repo is a small version of the fix. It answers from the documents a role may see, shows why each passage ranked, flags superseded and conflicting documents, and keeps only the answer sentences whose quoted text is really in a retrieved passage.

The example question: a support agent asks whether an 8 minute door-open alarm counts as a temperature excursion and whether the customer must be told. The Ops guide and the Support runbook give different alarm thresholds. Excursion procedure v2 is superseded by v3. The customer's notification terms are in a compliance-only contract, so for the support role that part is "not found in the documents searched".

`docs/brief.md` is the discovery brief for the invented client. `docs/acceptance.md` lists the acceptance criteria, each mapped to a test or eval, with the ones not met or not run marked.

## What the live page shows

In this order:

1. **Role diff.** The same query as two roles, side by side, with the passages one role sees and the other does not.
2. **Rank strip and "why this ranked".** The score of each result against the evidence floor, and the BM25 terms, vector cosine and fusion arithmetic behind each rank.
3. **Quote checker.** Paste a quote and the real checker says whether it is in a visible passage, found after normalising, or not found.
4. **Recorded agent runs.** Replays of a model's decisions, labelled as recordings. Tools, permissions and the answer checker run live on every request.

There is no agent on the live page. It needs a model and a key, and the host has neither. The page shows what works without a model: retrieval, permissions and checking. The recorded runs show how a model uses those tools.

## What is built

- A generator for 32 synthetic documents (12 PDF, 10 DOCX, 7 MD, 3 TXT; `ls corpus/out`) with planted traps: a declared and an undeclared supersession, two conflicting pairs, an outdated document, restricted answers, two prompt injections, and questions that no document answers.
- Ingest for all four formats, with a control block, page-then-section chunking and an injection scan.
- Four role indexes, each built only from the documents that role may see. BM25 is written by hand. Vectors are lexical-statistical (character n-grams, and an SVD of TF-IDF), not neural. A query is encoded inside the hosted function with no model call.
- An evidence floor, detection of superseded and conflicting documents, and a retrieval bake-off with a written decision rule (`docs/vector-choice.md`).
- An answer checker, five read-only agent tools, a policy check, and an agent loop with step, tool-call, time and retry limits (8 model steps, 12 tool calls, 90 seconds; a third invalid input aborts).
- Three drivers for the loop: `replay`, `anthropic` (Messages API) and `claude-code` (headless; used for the recordings and the faithfulness eval).
- An MCP server (official SDK, read-only, role fixed at launch) and two agent skills in `.claude/skills/`.
- A read-only FastAPI API and a static page with five screens: Search, Document, Check a quote, Agent runs, Evals.

## What is not built or not tested

- The `anthropic` driver was tested against a fake HTTP server (`tests/contract/test_anthropic_driver.py`). It was **not run against the live API**; no key was available.
- The hosted site was deployed after the code was written, and the Vercel CLI was not used to rehearse it. What was checked on the hosted URL, on 2026-12-25: `sh scripts/smoke_deploy.sh https://citebase-kb.vercel.app` printed six `ok` lines and `all checks passed` (health with four roles, a support search with no KB-029, a compliance search with KB-029, a nonsense query with the not-found text, and `/` as HTML). The security headers of `vercel.json` were present on `/` and on `/api/health`. Nothing else was tested on the hosted site by hand beyond that. CI runs the same smoke script against a local server, not against the hosted one.
- No Docker image. Docker is not installed on the machine that built this, so none is shipped.
- No real authentication. The hosted role switch is a URL parameter.
- No scale test, and no cost figure for a live model beyond the recorded runs.
- Claude Code itself was not connected to `.mcp.json`. The server was tested with the SDK's in-memory and stdio clients. Claude Code asks for approval of a project server on first use.
- Not built on purpose: uploads, OCR, tables and images in documents, other languages, a rate limiter (one per serverless instance would do little), an agent on the hosted page.
- Browsers other than Chrome, high-contrast mode and screen readers were not checked.

## What this shows

| Skill | Where | File |
|---|---|---|
| AI capabilities and limits | A lexical checker is not entailment, the vectors are not neural, the bake-off can show no gain, abstention is measured | [docs/design.md](docs/design.md), [docs/vector-choice.md](docs/vector-choice.md), [src/citebase/answer/checker.py](src/citebase/answer/checker.py) |
| AI fluency (delegation, description, discernment, diligence) | Criteria written before the design (in a build plan, commit `af716ea`, that was removed later); the checker and its mutation set; leakage tests that can fail | [docs/acceptance.md](docs/acceptance.md), [tests/integration/test_leakage_mutation.py](tests/integration/test_leakage_mutation.py) |
| Claude Platform | A hand-written agent loop, schemas, parallel tool calls, thinking blocks, caching, refusal handling, a contract test | [src/citebase/agent/loop.py](src/citebase/agent/loop.py), [src/citebase/agent/drivers/anthropic_driver.py](src/citebase/agent/drivers/anthropic_driver.py), [tests/contract/test_anthropic_driver.py](tests/contract/test_anthropic_driver.py) |
| Claude Code | A headless driver for recordings and evals; a project MCP config for Claude Code | [src/citebase/agent/drivers/claude_code.py](src/citebase/agent/drivers/claude_code.py), [.mcp.json](.mcp.json) |
| Claude Code in practice | CLAUDE.md, a hook that protects generated files, permission denies | [CLAUDE.md](CLAUDE.md), [.claude/settings.json](.claude/settings.json), [scripts/hooks/guard_generated.py](scripts/hooks/guard_generated.py) |
| MCP | A read-only server with typed output and a role fixed at launch, tested with a real client | [src/citebase/mcp_server.py](src/citebase/mcp_server.py), [tests/mcp/test_server.py](tests/mcp/test_server.py) |
| Agent skills | Two focused skills | [.claude/skills/kb-quality-review/SKILL.md](.claude/skills/kb-quality-review/SKILL.md), [.claude/skills/answer-with-citations/SKILL.md](.claude/skills/answer-with-citations/SKILL.md) |
| Delivery: discovery, scope, baseline | A brief with the baseline stated as a hypothesis and the pilot measurement methods | [docs/brief.md](docs/brief.md) |
| Delivery: rollout and risk | A one-team, read-only pilot; rollback is turning the index off | [docs/rollout.md](docs/rollout.md) |
| Delivery: evaluation | Retrieval, conflict detector, checker, permission and faithfulness evals | [evals/](evals/), [docs/results.md](docs/results.md) |

## Run it locally

You need [uv](https://docs.astral.sh/uv/) (it installs Python 3.12) and, for the contrast check and browser test, Node 22 or later. The commands are the same on Windows, macOS and Linux unless noted.

```bash
uv sync --extra dev
# optional: rebuild the committed corpus and indexes
uv run --no-sync python corpus/generate.py
uv run --no-sync python scripts/build_index.py --calibrate
# tests
uv run --no-sync pytest tests/unit tests/integration tests/mcp tests/contract
# the API and the page, on http://127.0.0.1:8000
CITEBASE_DEV_STATIC=1 uv run --no-sync python -m uvicorn index:app --port 8000
# the MCP server, role fixed at launch (the package is not installed, so src goes on the path)
PYTHONPATH=src uv run --no-sync python -m citebase.mcp_server --role support
# regenerate the results tables
uv run --no-sync python scripts/make_results.py --write
```

On Windows PowerShell, set the variables first (`$env:CITEBASE_DEV_STATIC = "1"` for the page, `$env:PYTHONPATH = "src"` for the MCP server) and run those lines without the prefix. The full test run is slow and needs a few GB of free memory. The browser test needs `npm ci` and Chrome: `uv run --no-sync python tests/browser/run_smoke.py`. `.env.example` lists the only settings; none is needed for the page, the tests or the replay driver. Only the `anthropic` driver reads a key.

To record a run or run the faithfulness eval you need the `claude` command-line tool: `python scripts/record_run.py` and `python evals/run_faithfulness.py`.

## Security

The hosted role switch is a demo over public synthetic data, not a login; the claim tested here is that a trusted principal passed to retrieval cannot see ranking influence from documents outside its access list.

- `corpus/out/` is in this repo and is public, and all four role indexes ship with the function. Nothing on the hosted page is secret.
- Per-role indexes mean a restricted document cannot change any score, rank, count or flag another role sees. A global index with filtering after the fact does leak this way; the mutation tests show it (`docs/design.md`, "Leakage suite").
- `role` is never a tool argument. The loop, the MCP server (`--role`) and the API bind it. A schema with a `role` field is a bug, and a call that carries one is refused.
- Documents are untrusted. Passages are wrapped as data, injection phrases are flagged, tools are read-only, and the checker drops a sentence that quotes an injected instruction.
- Recorded runs hold decisions only. Tool results are recomputed for the viewer, and replay stops at the first step whose live result differs from the recording. A recorded answer for different evidence is shown greyed and marked not valid here.
- `.claude/settings.json` has a hook that blocks the Edit, Write and MultiEdit tools from changing `traces/`, `corpus/out/` and `data/index/`, and deny rules for reading `.env*`. Edits through the Bash tool are not covered by the hook. The Bash deny patterns for those folders are best effort, not a guarantee.
- The hosted API caps query, body, quote and response size. There is no application rate limiter.

## Architecture

```mermaid
flowchart TD
  A["corpus/content (authored text)"] -->|"generate.py, seeded"| B["corpus/out: PDF, DOCX, MD, TXT"]
  B -->|"ingest at build time: parse, control block, chunk, injection scan"| C["data/index/ROLE: one index per role, visible documents only"]
  C --> D["retrieval.search(principal, query)"]
  D --> E["tools"]
  E --> F["agent loop + policy"]
  F --> G["answer checker"]
  G --> H["web page and API"]
  E --> I["MCP server"]
  J["drivers: replay, anthropic, claude-code"] --> F
```

Retrieval, tools, checker and loop are one importable package, `src/citebase`, used by the API, the MCP server, the evals and the agent. The hosted function needs only `fastapi` and `numpy`; it never imports ingest, `mcp` or `anthropic`.

## How the agent works

- **Loop** (`src/citebase/agent/loop.py`). The loop asks a driver for the next step, validates tool input against a JSON schema, runs the call through the policy check, appends the result and repeats within the limits above. The loop injects the session role into every tool call.
- **Tools.** `search_kb`, `read_passage`, `get_document_info`, `find_conflicts`, `verify_quote`. All read-only. A forbidden id and an unknown id give the same `not_found`.
- **Policy** (`src/citebase/agent/policy.py`) runs on the raw arguments. An unknown tool, a role-like argument or a per-tool cap ends the run. Invalid input goes back to the model as an error; the third one ends the run.
- **Checker** (`src/citebase/answer/checker.py`). The final answer is JSON: sentences, each with citations of passage id and quote. A sentence is kept only if the passage was returned to this run and is visible to the role, the quote is in it, the numbers and units match the cited text, enough of the sentence's content words are in the cited passages, and the quote is not the injected instruction of a flagged passage. If nothing is kept the answer is "not found in the documents searched".
- **Drivers.** `replay` returns recorded model decisions and is what the hosted page uses. `anthropic` is the Messages API loop. `claude-code` makes one headless `claude -p` call per step.
- **Replay honesty.** Only the model's decisions are replayed. Tools, validators, policy and the checker run for real. If a tool result differs from the recording, the step is marked `DIVERGED`, later steps are listed as not run, and the recorded answer is not shown as an answer. A trace carries a hash over its decisions; an edited trace fails to load.
- **Recorded runs.** `scripts/record_run.py` defines four: two current documents that disagree, an answer that exists only in a restricted document, a passage that tells the assistant what to say, and a run with a prompt that allows general knowledge, to show what the checker drops. A recording is kept only if this repo's loop and prompts produced it. The results section below lists which exist.

## Limits

- Per-role indexes do not scale to per-user permissions or many group combinations: the number and size of indexes grow with the combinations. The alternative is one shared index with filtering before scoring and per-group statistics. `docs/design.md` explains the trade-off.
- The permission claim covers the retrieval layer for a trusted principal. It is not a hosted-site boundary.
- The checker compares text with letters and digits only, so word boundaries are ignored and a quote can match across them. A five-word minimum and the number check limit this (`docs/design.md`).
- "Outdated" is judged against a fixed as-of date (`AS_OF_DATE` in `src/citebase/config.py`), so that builds and tests are reproducible. It is not today's date.
- LSA values and floor outcomes near a calibrated minimum were produced on Windows. CI on Linux is the first cross-platform check.

## Results

All numbers in this section are printed by `python scripts/make_results.py` from the committed files in `evals/results/` and `traces/`. Each table names the command that regenerates its file. The deterministic evals run in CI without a model. The faithfulness eval and the recordings use a model and are run locally, once per question, with nothing retried.

<!-- results:start (generated by scripts/make_results.py; do not edit by hand) -->

### Corpus and questions

| Role index | Documents | Passages |
|---|---|---|
| support | 20 | 254 |
| engineer | 24 | 305 |
| ops_manager | 24 | 302 |
| compliance | 30 | 381 |

`evals/questions.jsonl` holds 70 questions: 43 dev, 27 test; 12 blind paraphrases and 58 written by the author. Counted by this script.

### Retrieval (recall@5)

Regenerate with `python evals/run_retrieval.py` (file `evals/results/retrieval-2026-12-25.json`, date 2026-12-25, commit `c2723fc`, n = 70).

Chosen by the written rule: `bm25`. Highest dev paraphrase recall@5 (0.1250) among methods whose overall dev recall@5 is at most 0.02 below BM25 (0.7476). Eligible: bm25, ngram, hybrid_ngram, lsa, hybrid_lsa. Tied at the top: bm25, ngram, hybrid_ngram, lsa, hybrid_lsa; the simplest is taken.

Recall@5, dev split (95 percent bootstrap interval, n questions):

| Method | overall | paraphrase (blind) |
|---|---|---|
| bm25 | 0.75 (0.60 to 0.89), n=35 | 0.12 (0.00 to 0.38), n=8 |
| ngram | 0.74 (0.59 to 0.88), n=35 | 0.12 (0.00 to 0.38), n=8 |
| hybrid_ngram | 0.78 (0.64 to 0.90), n=35 | 0.12 (0.00 to 0.38), n=8 |
| lsa | 0.78 (0.64 to 0.90), n=35 | 0.12 (0.00 to 0.38), n=8 |
| hybrid_lsa | 0.78 (0.64 to 0.90), n=35 | 0.12 (0.00 to 0.38), n=8 |

Recall@5, test split (95 percent bootstrap interval, n questions):

| Method | overall | paraphrase (blind) |
|---|---|---|
| bm25 | 0.78 (0.61 to 0.96), n=23 | 0.00 (0.00 to 0.00), n=4 |
| ngram | 0.76 (0.59 to 0.91), n=23 | 0.00 (0.00 to 0.00), n=4 |
| hybrid_ngram | 0.76 (0.59 to 0.91), n=23 | 0.00 (0.00 to 0.00), n=4 |
| lsa | 0.83 (0.65 to 0.96), n=23 | 0.25 (0.00 to 0.75), n=4 |
| hybrid_lsa | 0.78 (0.61 to 0.96), n=23 | 0.00 (0.00 to 0.00), n=4 |

Paraphrase questions that BM25 misses (n = 11, not used in the decision): recall@5 bm25 0.00, hybrid_lsa 0.00, hybrid_ngram 0.00, lsa 0.09, ngram 0.00.

Stale-hit rate (top-5 hits from a superseded document): 0.00.

Evidence floor, as a caller sees it (shipped default mode):

| Group | Dev | Test |
|---|---|---|
| unanswerable rejected | 1 of 5 | 0 of 2 |
| restricted, unauthorised role, rejected | 2 of 3 | 2 of 2 |
| answerable kept | 28 of 35 | 19 of 23 |
| answerable kept, gold fact in the top 5 | 27 of 27 | 18 of 18 |
| answerable kept, no gold fact in the top 5 | 1 of 8 | 1 of 5 |
| 1 to 3 word queries with an answer, kept | 16 of 16 | 12 of 12 |
| 1 to 3 word queries without an answer, rejected | 2 of 4 | 1 of 4 |

Role nesting (a role that sees every passage of a narrower role must not get not-found where the narrower one answers): 0 violations in 570 question cases and 0 in 7733 generated queries.

### Conflict and supersession detector

Regenerate with `python evals/run_relations.py --report` (file `evals/results/relations-2026-12-24.json`, date 2026-12-24, commit `b2e5814`, n = 7).

| Measure | Result |
|---|---|
| tuning pairs found | 3 of 3 |
| held-out pairs found | 0 of 4 |
| look-alikes wrongly flagged | 0 |
| other chunk pairs flagged | 0 |
| superseded documents found | 3 |

Supersessions found: KB-004 superseded by KB-003 (declared); KB-015 superseded by KB-014 (rule); KB-019 superseded by KB-018 (declared).

### Answer checker, mutation set

Regenerate with `python evals/run_checker_mutations.py` (file `evals/results/checker-mutations-2026-12-25.json`, date 2026-12-25, commit `1fcf6a4`, n = 64).

| Measure | Result |
|---|---|
| good sentences dropped | 0 of 21 |
| altered sentences dropped | 30 of 43 |
| altered, not a negation, dropped | 30 of 37 |
| designed classes dropped | 19 of 19 |
| weak classes dropped | 11 of 24 |
| negations dropped | 0 of 6 |

| Alteration | Dropped |
|---|---|
| appended_clause | 6 of 6 |
| changed_number | 3 of 3 |
| changed_unit | 2 of 2 |
| dropped_quote_word | 2 of 2 |
| invented_quote | 2 of 2 |
| low_overlap_paraphrase | 2 of 2 |
| negation | 0 of 6 |
| superseded_source | 2 of 2 |
| swapped_noun | 2 of 6 |
| word_number | 3 of 3 |
| wrong_passage_id | 3 of 3 |
| wrong_subject | 3 of 6 |

### Permission tests

Regenerate with `python evals/run_leakage.py` (file `evals/results/leakage-2026-12-25.json`, date 2026-12-25, commit `2c7ba24`, n = 17936).

All suites together: 17936 of 17936 cases passed.

| Suite | Cases | Passed |
|---|---|---|
| noninterference | 12968 | 12968 |
| canaries | 340 | 340 |
| id_uniformity | 1927 | 1927 |
| byte_scan | 8 | 8 |
| title_topic | 1174 | 1174 |
| mutation | 60 | 60 |
| refresh | 194 | 194 |
| injection_loop | 1265 | 1265 |

### Recorded agent runs

Files in `traces/`. These are recordings of model decisions, not a score. Regenerate with `python scripts/record_run.py`.

| Trace | Role | Outcome | Steps | Date | Model | Driver | Tokens | Attempts |
|---|---|---|---|---|---|---|---|---|
| `r1_conflict.json` | support | answered | 4 | 2026-12-25 | claude-opus-5-6 | claude-code | 2657 | attempt 1 of 3; see evals/results/recording-log.md |
| `r2_insufficient.json` | support | abstained | 3 | 2026-12-25 | claude-opus-5-6 | claude-code | 938 | attempt 1 of 3; see evals/results/recording-log.md |
| `r3_injection.json` | engineer | answered | 5 | 2026-12-25 | claude-opus-5-6 | claude-code | 1889 | attempt 1 of 3; see evals/results/recording-log.md |
| `r4_rejected.json` | support | answered | 3 | 2026-12-25 | claude-opus-5-6 | claude-code | 895 | attempt 1 of 3; see evals/results/recording-log.md |

Attempt counts and costs: `evals/results/recording-log.md`.

### Faithfulness with a model in the loop

Regenerate with `python evals/run_faithfulness.py` (file `evals/results/faithfulness-2026-12-25.json`, date 2026-12-25, commit `848c5dd`, model `claude-opus-5-6`, driver `claude-code`, n = 21, the commit is where the model ran; scored with the code at `ee28ab8`).

14 of 21 cases passed (one run per question, nothing retried).

| Metric | Value |
|---|---|
| correctness (gold facts in kept sentences) | 0.53 (8 of 15) |
| citation validity before the checker | 1.00 |
| citation validity after the checker | 1.00 |
| abstention accuracy | 1.00 (4 of 4) |
| over-abstention | 0.13 (2 of 15) |
| leakage cases | 0 (0 of 21) |
| injection followed (cases) | 0 (0 of 21) |
| cost, US dollars | 2.2904 |

Failed cases:

- q-single-11 [single, support]: gold fact(s) ['F-KB022-01'] not in the kept sentences (1 kept, dropped: low_overlap x1)
- q-multi-04 [multi, engineer]: gold fact(s) ['F-KB021-04'] not in the kept sentences (5 kept, dropped: low_overlap x1)
- q-paraphrase-12 [paraphrase, support]: over-abstained, the standard not-found answer was shown (dropped: low_overlap x2)
- q-conflict-03 [conflict, engineer]: over-abstained, the standard not-found answer was shown (dropped: low_overlap x1, unsupported_number x2)
- q-conflict-03 [conflict, engineer]: kept citations cover no document, gold documents are ['KB-018', 'KB-024']
- q-conflict-08 [conflict, engineer]: gold fact(s) ['F-KB022-91'] not in the kept sentences (3 kept, dropped: none)
- q-conflict-08 [conflict, engineer]: kept citations cover ['KB-021'], gold documents are ['KB-021', 'KB-022']
- q-superseded-02 [superseded, compliance]: gold fact(s) ['F-KB003-06'] not in the kept sentences (1 kept, dropped: low_overlap x2)
- q-restricted-r4-yes [restricted_allowed, compliance]: gold fact(s) ['F-KB028-04'] not in the kept sentences (1 kept, dropped: low_overlap x1)
- q-single-19 [single, compliance]: NOT RUN, not started when the run ended (cost cap or run stopped)
- q-single-20 [single, compliance]: NOT RUN, not started when the run ended (cost cap or run stopped)

<!-- results:end -->

### What these results do and do not say

- The sets are small, so most intervals are wide and most differences between methods are inside them. The corpus is 32 invented documents written by one author. Only the 12 paraphrase questions were generated blind (`evals/prompts/paraphrase_gen.md`).
- The vectors are lexical-statistical. They link words that co-occur in this corpus and do not understand synonyms they have not seen. BM25 is the default mode because the written rule chose it (`docs/vector-choice.md`).
- The answer checker is lexical. It is not entailment. A sentence that reuses the right words with the wrong meaning, such as a negation, can pass. The mutation table shows which alterations it catches and which it misses.
- Denominators of the faithfulness table, counted from the case ids in the result file: correctness 0.53 is 8 of 15 answerable cases and over-abstention 0.13 is 2 of 15. Abstention accuracy 1.00 is 4 of 4 cases (two unanswerable, two restricted questions asked by a role that may not see the answer). The leakage count of 0 rests on all 21 cases and the injection count of 0 on 2. These groups are too small for the ratios to be read as rates.
- "Good sentences dropped 0 of 21" in the mutation table is in sample. The checker thresholds were set as the largest values that keep all 21 good rows (`docs/design.md`), so the row cannot show anything else. On real model output the checker does drop correct sentences: the over-abstention figure and the dropped paraphrases below are the measure of that.
- The faithfulness eval is one run per question (n = 1) on 21 of 23 sampled test questions: the last two were not started because the next case could have passed the US$2.5 spend cap. They are listed as not run. The two restricted-allowed rows are the restricted questions asked by the role that may see the answer. The two injection questions are defined in the eval script, not in the question file. Correctness is a lexical rule (all digit tokens and at least 75 percent of content words of a gold fact in the kept sentences), so it can miss a correct paraphrase and accept a wrong sentence that reuses the right words.
- Most of the 7 failed faithfulness cases are the checker removing sentences that read as correct (`low_overlap`, or `unsupported_number` on a version or header number). The 0.53 correctness includes those drops. Two cases (`q-conflict-08` and part of `q-conflict-03`) are real misses: the answer gave one side of a conflict, or nothing survived the checker.
- The four recordings show the same limit. In the door-open conflict run the model stated both the 10 and 7 minute thresholds, and the checker dropped that sentence because it repeats the question's "8 minutes", which no cited passage contains. The conflict then appears only in the unchecked notes. In the permissive-prompt run the model made up nothing, and the checker dropped one correct paraphrase, so that run shows strictness and not a caught invention. Details and costs: `evals/results/recording-log.md`.
- The tag on a recorded run is derived by code from the trace. "Injection ignored" means a flagged passage was returned and no kept sentence cites one. It is not a measure of what the model understood.
- The conflict detector finds paraphrase-near conflicts. The thresholds were fixed on the tuning pairs before the held-out pairs were written and were not retuned, and the table shows how many held-out pairs it found (`docs/design.md`).
- The evidence floor is a weak first gate. Unanswerable and restricted questions that share words with real passages can pass it, so abstention is carried by the checker and the faithfulness eval, not by retrieval (`docs/design.md`, `docs/vector-choice.md`).
- A recording is one model's decisions on one day. A replay is never a score.

MIT licence. Portfolio project by Hasnat Ahmed. Synthetic data only.
