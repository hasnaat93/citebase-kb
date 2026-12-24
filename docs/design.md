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
