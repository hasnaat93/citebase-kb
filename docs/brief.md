# Discovery brief: Kestrel Cold Logistics knowledge search

Kestrel Cold Logistics is an invented company, and there is no real client, user or measurement behind this brief. It is written the way a first brief for a real client would be, so a reader can judge the scoping. All documents are synthetic.

## The company

A refrigerated freight carrier with 11 depots and about 400 reefer trailers. Its systems are Kestrel Fleet Telemetry (trailer temperature and door sensors), the Booking API and the Dock Scheduler.

## Users

| Role | Does what | Sees |
|---|---|---|
| Support agent | Answers customer calls about loads and alarms | public and support documents |
| Telemetry engineer | Maintains sensors and the Telemetry API | support documents and engineering documents |
| Operations manager | Depots, capacity, carriers; also HR documents for their staff | support documents, ops and HR documents |
| Compliance auditor | Policies, audits, security reviews, customer terms | everything except HR |

## Problem

Knowledge sits in a shared drive of PDFs, Word files and a wiki export. People search by file name and then ask in a chat channel. Three things go wrong:

1. Wrong answers from old or conflicting documents. Old versions stay next to new ones, and two teams keep runbooks that disagree.
2. No way to check where an answer came from.
3. Fear that an AI search would show HR or audit files to the wrong person. Restricted files sit in the same drive with folder permissions that nobody audits.

## Baseline (a hypothesis)

There is no measured baseline. The assumption is that finding a sourced answer is slow, that wrong-version answers happen, and that some restricted files are over-shared. None of this is measured. The pilot would measure it, in three ways, and no figure is claimed before then:

1. **Time to a sourced answer.** An observer times 20 real support questions, with and without the tool.
2. **Wrong-version rate.** Audit a sample of 50 real queries per period. A query counts as wrong-version when the answer cites a superseded or conflicting document without saying so.
3. **Restricted documents surfaced.** Count, from the access log, the restricted documents shown to a role that should not see them. The target is zero.

## Success measures

These are targets. The repo reports what was measured, including misses (`docs/results.md`).

- Retrieval recall on a held-out question set, and whether a vector method beats BM25 on paraphrased questions. A null result is an acceptable headline.
- No permission leakage across all leakage tests, for a trusted principal passed to retrieval.
- Every sentence in a delivered answer carries a quote that a checker found in a retrieved passage the role may see. Altered or invented claims are dropped.
- A question the documents do not answer gets "not found in the documents searched".
- A user can see why a passage ranked and check any quote without a model.

## Non-goals

- Real authentication. The hosted role switch is a demo.
- Uploads on the hosted site.
- OCR and scanned PDFs, tables and images inside documents, other languages.
- Any write tool exposed publicly.
- Automatic repair of conflicting documents. The quality skill only suggests.
- A claim of neural-quality embeddings. The vectors are lexical-statistical.
- An interactive agent on the hosted site, which needs a model and a key.
- A rate limiter.

## Open questions for the client

- Which document stores hold the real files, and which carry usable permission data?
- Who owns each document family, and who resolves a conflict between two current documents?
- Which questions do support agents ask most often? Those become the question set.
- What may leave the network? That decides whether a hosted model is allowed at all.
