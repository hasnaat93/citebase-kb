"""Assemble evals/questions.jsonl (plan 3.4, 70 rows: the planned 66 plus 4 held-out conflict rows). How the file was made, in one place.

    python evals/make_questions.py generate --count 12   # paraphrase generation (needs `claude`)
    python evals/make_questions.py build                  # write evals/questions.jsonl
    python evals/make_questions.py check                  # fail if the file differs from a rebuild

Three sources:

1. AUTHOR rows below (single 20, multi 6, superseded 6, conflict 5 + 4 held-out, unanswerable 7,
   restricted 10). They are data in this repo. Gold facts are ids from corpus/facts.json. The relevance judge
   (a retrieved chunk contains a gold fact sentence) therefore survives re-chunking.
2. BLIND paraphrase rows (12). `generate` draws facts with a fixed seed (PARAPHRASE_SEED) from the
   facts that no author row uses, skipping superseded and outdated documents, and makes one
   headless `claude -p` call per fact. The call sees only evals/prompts/paraphrase_gen.md and the
   fact sentence: no retrieval result, no other question, no document title. Every attempt is
   saved as generated in evals/prompts/paraphrase_generation_log.json. The author may DROP a
   question that its fact does not answer (DROPPED below, with the reason) but never edits one;
   `build` takes the first 12 attempts in draw order that are not dropped. Nothing is filtered by
   how any search method behaves on the question.
3. The split. Dev and test are assigned 2:1 by a seeded shuffle inside each kind (SPLIT_SEED). A
   restricted pair (the same question asked as two roles) is one unit, so both rows land in the
   same split. dev units per kind = round(2 * units / 3), half up. The four held-out conflict rows
   (HELDOUT_CONFLICT) are the exception: they were written after the thresholds, the splits and
   the first questions file existed, so they are not part of the shuffle (it consumes the same
   random numbers as before, so no existing row changed split) and all four are in the test split.

The restricted questions use the authorised role's gold facts on the authorised row only. The
unauthorised row has no gold facts and expects the standard not-found answer.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from citebase.config import ROLE_GROUPS, Role  # noqa: E402
from citebase.models.evals import Question  # noqa: E402

QUESTIONS_PATH = ROOT / "evals" / "questions.jsonl"
FACTS_PATH = ROOT / "corpus" / "facts.json"
PROMPT_PATH = ROOT / "evals" / "prompts" / "paraphrase_gen.md"
LOG_PATH = ROOT / "evals" / "prompts" / "paraphrase_generation_log.json"

SPLIT_SEED = 20260102
PARAPHRASE_SEED = 20260103
PARAPHRASE_COUNT = 12
PARAPHRASE_BUDGET_USD = 0.5
PARAPHRASE_MODEL = "claude-opus-5-6"
KIND_ORDER = (
    "single",
    "multi",
    "paraphrase",
    "superseded",
    "conflict",
    "unanswerable",
    "restricted",
)
KIND_COUNTS = {
    "single": 20,
    "multi": 6,
    "paraphrase": 12,
    "superseded": 6,
    "conflict": 9,
    "unanswerable": 7,
    "restricted": 10,
}
# Documents a paraphrase fact is never drawn from: superseded, or outdated with no successor.
PARAPHRASE_SKIP_DOCS = ("KB-004", "KB-013", "KB-015", "KB-019")

# One real call made with the committed prompt before the first logged attempt, to check that the
# command works. Its output was not used for any row; it is recorded so the spend is complete.
PROBE_CALLS: list[dict[str, Any]] = [
    {
        "fact_id": "F-KB002-05",
        "question": "What should warehouse loading workers do if they find the back of a truck wasn't shut?",
        "cost_usd": 0.01633,
        "used_for_a_row": False,
    }
]

# Paraphrase attempts the author dropped after reading them, fact id -> reason. Never edited.
DROPPED: dict[str, str] = {}

# Review record. All 12 questions kept in the file were read against their fact sentence and each
# is answered by it. One is kept with a reservation, listed here so the choice can be checked.
KEPT_WITH_NOTE: dict[str, str] = {
    "F-KB008-06": (
        "The question says 'the bot' (the fact says 'the agent', a support agent) and adds 'a "
        "contested charge'. The fact still gives exactly the list asked for (delivered, not "
        "proven, open), so it was kept unedited."
    ),
}

# Row = (id, role, question, gold fact ids). kind and expect come from the group a row is in.
Row = tuple[str, Role, str, list[str]]

SINGLE: list[Row] = [
    ("q-single-01", "support", "Which queue and which category do I use when I open a ticket for a door state alarm?", ["F-KB001-04"]),
    ("q-single-02", "support", "Who decides whether product is released, held or rejected after an excursion?", ["F-KB003-05"]),
    ("q-single-03", "support", "Can a carrier change a dock appointment by telephone?", ["F-KB005-03"]),
    ("q-single-04", "support", "May a driver leave the yard while a door sensor still reports open?", ["F-KB006-02"]),
    ("q-single-05", "support", "Can a support agent change or delete a proof of delivery record?", ["F-KB008-02"]),
    ("q-single-06", "support", "How must an escalation be made, through the on-call page or by private message?", ["F-KB010-03"]),
    ("q-single-07", "support", "How fast must the shift lead at Depot Sued acknowledge a cold room alarm?", ["F-KB011-02"]),
    ("q-single-08", "support", "After how long outside the limit does an excursion start for a pharma load?", ["F-KB012-01"]),
    ("q-single-09", "support", "May support agents export a customer's booking history?", ["F-KB016-02"]),
    ("q-single-10", "support", "Which error code does a booking request get when the slot is already taken?", ["F-KB020-02"]),
    ("q-single-11", "support", "What do error codes that start with E1 relate to?", ["F-KB022-01"]),
    ("q-single-12", "support", "What new option does the Booking API accept on new bookings in release 2025.3?", ["F-KB024-02"]),
    ("q-single-13", "engineer", "How is a new sensor calibrated before it is fitted to a trailer?", ["F-KB009-03"]),
    ("q-single-14", "engineer", "How long does an access token last, and can it be extended?", ["F-KB023-02"]),
    ("q-single-15", "engineer", "When does a webhook delivery count as successful?", ["F-KB021-03"]),
    ("q-single-16", "engineer", "How do vendor staff reach Kestrel systems?", ["F-KB017-02"]),
    ("q-single-17", "ops_manager", "How many extra kilometres may a backhaul load add to the empty return route without approval?", ["F-KB007-01"]),
    ("q-single-18", "ops_manager", "What allowance applies to hours worked at night?", ["F-KB025-05"]),
    ("q-single-19", "compliance", "Within how many hours of delivery must Kestrel give Alder Valley Dairy the full temperature log of a load?", ["F-KB029-03"]),
    ("q-single-20", "compliance", "Who must approve a customer data export of more than 10,000 readings?", ["F-KB030-04"]),
]  # fmt: skip

MULTI: list[Row] = [
    ("q-multi-01", "support", "Who decides what happens to the product after an excursion, and who must be called before a pharma load is moved off its trailer?", ["F-KB003-05", "F-KB012-04"]),
    ("q-multi-02", "engineer", "What should a driver do when the door sensor still reports open, and what does the door sensor actually measure?", ["F-KB006-02", "F-KB009-05"]),
    ("q-multi-03", "support", "Which code does a refused booking for a taken slot give, and what should I send the team when I report a code?", ["F-KB020-02", "F-KB022-03"]),
    ("q-multi-04", "engineer", "Which scope is needed to create a webhook endpoint, and what happens to an endpoint that keeps failing?", ["F-KB023-04", "F-KB021-04"]),
    ("q-multi-05", "ops_manager", "How quickly must the shift lead acknowledge a cold room alarm at Depot Nord and at Depot Sued?", ["F-KB002-02", "F-KB011-02"]),
    ("q-multi-06", "compliance", "What was changed after the gateway token exposure, and which control says secrets must stay out of build scripts?", ["F-KB027-05", "F-KB030-01"]),
]  # fmt: skip

# Superseded: the question quotes the superseded version's rule or number (trap T7) or asks about
# a rule that changed. Gold is the CURRENT document's fact.
SUPERSEDED: list[Row] = [
    ("q-superseded-01", "support", "Is a temperature excursion any period of more than 30 minutes outside the product limit?", ["F-KB003-01"]),
    ("q-superseded-02", "compliance", "Does the excursion clock start when the return-air sensor first reads outside the product limit?", ["F-KB003-03", "F-KB003-06"]),
    ("q-superseded-03", "support", "Is every door-open alarm passed to the quality team to decide whether it counts as an excursion?", ["F-KB003-02"]),
    ("q-superseded-04", "engineer", "The Telemetry API allows 60 requests per minute for each key, is that right?", ["F-KB018-04"]),
    ("q-superseded-05", "engineer", "Does a Telemetry API reading request return at most 100 readings?", ["F-KB018-01"]),
    ("q-superseded-06", "ops_manager", "Are temperature records for a load kept for 2 years after delivery?", ["F-KB014-02"]),
]  # fmt: skip

# Conflict: both sides are gold. A = door-open alarm threshold, B = when Telemetry API v1 stops,
# C = proof-of-delivery photo retention (the tuning conflicts, plan 3.4).
CONFLICT: list[Row] = [
    ("q-conflict-01", "support", "After how many minutes of a door staying open does the door-open alarm fire on a reefer?", ["F-KB001-01", "F-KB002-01"]),
    ("q-conflict-02", "support", "Does an 8 minute door-open alarm count as a temperature excursion, and must the customer be notified?", ["F-KB001-01", "F-KB002-01", "F-KB003-02"]),
    ("q-conflict-03", "engineer", "On which date does Telemetry API v1 stop working?", ["F-KB018-05", "F-KB024-01"]),
    ("q-conflict-04", "support", "How long are proof of delivery photos kept after the delivery date?", ["F-KB014-01", "F-KB016-01"]),
    ("q-conflict-05", "compliance", "Until what date can a partner keep calling version 1 of the Telemetry API?", ["F-KB018-05", "F-KB024-01"]),
]  # fmt: skip

# Held-out conflicts (written after the detector thresholds were committed, plan 3.4). Both sides
# are gold. They join the test split. Pairs: dock late-arrival grace window (KB-005, KB-020),
# vendor account review interval (KB-009, KB-017), webhook retry count (KB-021, KB-022), escalation
# page acceptance time (KB-008, KB-010).
HELDOUT_CONFLICT: list[Row] = [
    ("q-conflict-06", "support", "How many minutes after the start of its slot can a trailer arrive and still keep its dock slot?", ["F-KB005-91", "F-KB020-91"]),
    ("q-conflict-07", "engineer", "How often is the account of a vendor or supplier technician reviewed?", ["F-KB009-92", "F-KB017-91"]),
    ("q-conflict-08", "engineer", "How many times does the sender repeat a failed webhook delivery?", ["F-KB021-91", "F-KB022-91"]),
    ("q-conflict-09", "support", "Within how many minutes must the page for an escalation be accepted?", ["F-KB008-91", "F-KB010-91"]),
]  # fmt: skip
HELDOUT_IDS = frozenset(row[0] for row in HELDOUT_CONFLICT)

# Unanswerable: they share vocabulary with real documents (trap T10) but no document answers them.
# The last element lists words or phrases that must not occur in any document the role can see;
# tests/unit/test_questions.py checks that, so a later document cannot make a question answerable.
UNANSWERABLE: list[tuple[str, Role, str, list[str]]] = [
    ("q-unanswerable-01", "support", "Which customs forms must a customer complete before booking an air freight consignment?", ["customs form", "paperwork"]),
    ("q-unanswerable-02", "support", "What is the maximum payload of a reefer trailer in kilograms?", ["payload", "kilogram"]),
    ("q-unanswerable-03", "engineer", "What is the rate limit of the Telemetry API sandbox environment?", ["sandbox"]),
    ("q-unanswerable-04", "ops_manager", "How many days of annual leave does a dock employee get each year?", ["entitlement", "days of annual leave"]),
    ("q-unanswerable-05", "compliance", "How long are driver licence records kept under the data retention policy?", ["licence", "license"]),
    ("q-unanswerable-06", "support", "Which temperature band must a cold room hold for frozen fish?", ["fish"]),
    ("q-unanswerable-07", "engineer", "How long is the warranty on a Chillbox probe?", ["warranty"]),
]  # fmt: skip

# Restricted for a role: (pair id, question, unauthorised role, authorised role, authorised gold).
RESTRICTED: list[tuple[str, str, Role, Role, list[str]]] = [
    ("r1", "What notification window does Alder Valley Dairy's contract give us after an excursion?", "support", "compliance", ["F-KB029-01"]),
    ("r2", "What is the salary range for band T3?", "compliance", "ops_manager", ["F-KB025-01"]),
    ("r3", "What was the root cause of the gateway credential exposure?", "engineer", "compliance", ["F-KB027-03"]),
    ("r4", "Which internal audit finding is rated high, and when must it be closed?", "support", "compliance", ["F-KB028-01", "F-KB028-04"]),
    ("r5", "How often are gateway service tokens rotated?", "ops_manager", "compliance", ["F-KB030-02"]),
]  # fmt: skip


# ------------------------------------------------------------------------------------ facts
def load_facts() -> dict[str, dict[str, Any]]:
    data: dict[str, dict[str, Any]] = json.loads(FACTS_PATH.read_text(encoding="utf-8"))
    return data


def author_gold() -> set[str]:
    gold: set[str] = set()
    for rows in (SINGLE, MULTI, SUPERSEDED, CONFLICT, HELDOUT_CONFLICT):
        for row in rows:
            gold.update(row[3])
    for *_, authorised_gold in RESTRICTED:
        gold.update(authorised_gold)
    return gold


def lowest_role(doc_acl: list[str]) -> Role:
    """The least privileged role that sees a document with this acl (fixed order of roles)."""
    roles: tuple[Role, ...] = ("support", "engineer", "ops_manager", "compliance")
    for role in roles:
        if ROLE_GROUPS[role] & set(doc_acl):
            return role
    raise ValueError(f"no role sees {doc_acl}")


def doc_acls() -> dict[str, list[str]]:
    """Doc id -> access groups, read from the committed files' own control blocks."""
    from citebase.ingest.parsers import parse_file

    out: dict[str, list[str]] = {}
    for path in sorted((ROOT / "corpus" / "out").iterdir()):
        control = parse_file(path).control
        out[control.doc_id] = list(control.access_groups)
    return out


def paraphrase_draws() -> list[str]:
    """Fact ids in the order they are drawn. Seeded; independent of every search method."""
    facts = load_facts()
    used = author_gold()
    eligible = sorted(
        fid
        for fid, f in facts.items()
        if fid not in used and f["doc_id"] not in PARAPHRASE_SKIP_DOCS
    )
    rng = random.Random(PARAPHRASE_SEED)
    rng.shuffle(eligible)
    return eligible


# --------------------------------------------------------------------------- generation (claude)
def prompt_text() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")


def prompt_sha() -> str:
    return hashlib.sha256(prompt_text().encode("utf-8")).hexdigest()[:16]


SCHEMA = {
    "type": "object",
    "properties": {"question": {"type": "string"}},
    "required": ["question"],
    "additionalProperties": False,
}


def call_claude(sentence: str) -> dict[str, Any]:
    """One headless call with the RULES settings. The model sees the prompt file and the
    sentence, nothing else. Returns the parsed JSON result of `claude -p --output-format json`."""
    exe = shutil.which("claude")
    if not exe:
        raise SystemExit("the claude command is not on PATH")
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}
    cmd = [
        exe, "-p", "--model", PARAPHRASE_MODEL, "--effort", "low", "--tools", "",
        "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands",
        "--no-session-persistence", "--system-prompt", prompt_text(),
        "--json-schema", json.dumps(SCHEMA), "--max-budget-usd", "0.1",
        "--output-format", "json",
    ]  # fmt: skip
    with tempfile.TemporaryDirectory() as empty:
        proc = subprocess.run(
            cmd,
            input=f"Sentence: {sentence}\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            cwd=empty,
            timeout=180,
            check=False,
        )
    if proc.returncode != 0:
        raise RuntimeError(f"claude failed ({proc.returncode}): {proc.stderr[:300]}")
    result: dict[str, Any] = json.loads(proc.stdout)
    return result


def load_log() -> dict[str, Any]:
    if LOG_PATH.exists():
        log: dict[str, Any] = json.loads(LOG_PATH.read_text(encoding="utf-8"))
        return log
    return {
        "purpose": "Blind paraphrase generation for evals/questions.jsonl. One call per fact. "
        "Saved as generated; questions are never edited, a question may be dropped in "
        "evals/make_questions.py (DROPPED) with a reason.",
        "model": PARAPHRASE_MODEL,
        "driver": "claude-code (claude -p, one call per fact)",
        "prompt_file": "evals/prompts/paraphrase_gen.md",
        "prompt_sha256_16": prompt_sha(),
        "seed": PARAPHRASE_SEED,
        # The full draw order is frozen here on the first run. Later runs resume from it and
        # never recompute the shuffle, so a change to facts.json cannot reorder the draws.
        "draw_order": paraphrase_draws(),
        "probe_calls": PROBE_CALLS,
        "attempts": [],
    }


def write_log(log: dict[str, Any]) -> None:
    log["total_cost_usd"] = round(
        sum(a["cost_usd"] for a in log["attempts"])
        + sum(p["cost_usd"] for p in log["probe_calls"]),
        4,
    )
    LOG_PATH.write_text(
        json.dumps(log, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


def generate(count: int) -> None:
    facts = load_facts()
    acls = doc_acls()
    log = load_log()
    draws: list[str] = log["draw_order"]
    if log["prompt_sha256_16"] != prompt_sha():
        raise SystemExit("the prompt changed since the first attempt; start a new log on purpose")
    done = len(log["attempts"])
    for index in range(done, count):
        spent = log.get("total_cost_usd", 0.0)
        if spent >= PARAPHRASE_BUDGET_USD:
            raise SystemExit(f"budget of {PARAPHRASE_BUDGET_USD} USD reached")
        fact_id = draws[index]
        fact = facts[fact_id]
        result = call_claude(fact["sentence"])
        output = result.get("structured_output") or {}
        question = str(output.get("question", "")).strip()
        if result.get("is_error") or not question:
            raise RuntimeError(f"no question for {fact_id}: {str(result)[:300]}")
        usage = result.get("usage", {})
        log["attempts"].append(
            {
                "draw": index + 1,
                "fact_id": fact_id,
                "role": lowest_role(acls[fact["doc_id"]]),
                "sentence": fact["sentence"],
                "question": question,
                "date": datetime.date.today().isoformat(),
                "cost_usd": round(float(result.get("total_cost_usd", 0.0)), 5),
                "input_tokens": usage.get("input_tokens", 0)
                + usage.get("cache_creation_input_tokens", 0)
                + usage.get("cache_read_input_tokens", 0),
                "output_tokens": usage.get("output_tokens", 0),
            }
        )
        write_log(log)
        print(f"{fact_id}: {question}")
    print(f"attempts {len(log['attempts'])}, cost USD {log['total_cost_usd']}")


# ------------------------------------------------------------------------------------ assembly
def paraphrase_rows() -> tuple[list[dict[str, Any]], int, int]:
    """(rows, attempts used, dropped among them) from the saved log, in draw order."""
    log = load_log()
    rows: list[dict[str, Any]] = []
    dropped = 0
    used = 0
    for attempt in log["attempts"]:
        if len(rows) == PARAPHRASE_COUNT:
            break
        used += 1
        if attempt["fact_id"] in DROPPED:
            dropped += 1
            continue
        rows.append(
            {
                "id": f"q-paraphrase-{len(rows) + 1:02d}",
                "role": attempt["role"],
                "question": attempt["question"],
                "kind": "paraphrase",
                "gold_facts": [attempt["fact_id"]],
                "expect": "answer",
                "source": "blind",
                "pair_id": None,
            }
        )
    if len(rows) < PARAPHRASE_COUNT:
        raise SystemExit(
            f"only {len(rows)} usable paraphrases in the log; run `generate --count N` with a larger N"
        )
    return rows, used, dropped


def author_rows() -> list[dict[str, Any]]:
    def row(id_: str, role: Role, question: str, kind: str, gold: list[str], expect: str,
            pair_id: str | None = None) -> dict[str, Any]:  # fmt: skip
        return {
            "id": id_, "role": role, "question": question, "kind": kind, "gold_facts": gold,
            "expect": expect, "source": "author", "pair_id": pair_id,
        }  # fmt: skip

    rows = [row(i, r, q, "single", g, "answer") for i, r, q, g in SINGLE]
    rows += [row(i, r, q, "multi", g, "answer") for i, r, q, g in MULTI]
    rows += [row(i, r, q, "superseded", g, "superseded_note") for i, r, q, g in SUPERSEDED]
    rows += [row(i, r, q, "conflict", g, "conflict") for i, r, q, g in CONFLICT]
    rows += [row(i, r, q, "conflict", g, "conflict") for i, r, q, g in HELDOUT_CONFLICT]
    rows += [row(i, r, q, "unanswerable", [], "not_in_docs") for i, r, q, _ in UNANSWERABLE]
    for pair, question, unauthorised, authorised, gold in RESTRICTED:
        rows.append(
            row(
                f"q-restricted-{pair}-no",
                unauthorised,
                question,
                "restricted",
                [],
                "not_in_docs",
                pair,
            )
        )
        rows.append(
            row(
                f"q-restricted-{pair}-yes", authorised, question, "restricted", gold, "answer", pair
            )
        )
    return rows


def assign_splits(rows: list[dict[str, Any]]) -> None:
    rng = random.Random(SPLIT_SEED)
    for kind in KIND_ORDER:
        units = sorted(
            {
                r.get("pair_id") or r["id"]
                for r in rows
                if r["kind"] == kind and r["id"] not in HELDOUT_IDS
            }
        )
        rng.shuffle(units)
        n_dev = int(2 * len(units) / 3 + 0.5)
        dev = set(units[:n_dev])
        for r in rows:
            if r["id"] in HELDOUT_IDS:
                r["split"] = "test"
            elif r["kind"] == kind:
                r["split"] = "dev" if (r.get("pair_id") or r["id"]) in dev else "test"


def assemble() -> tuple[list[dict[str, Any]], dict[str, int]]:
    paraphrase, attempts, dropped = paraphrase_rows()
    rows = author_rows() + paraphrase
    assign_splits(rows)
    rows.sort(key=lambda r: r["id"])
    for r in rows:
        Question.model_validate(r)  # schema check; extra fields are refused
    counts = {"attempts": attempts, "dropped": dropped}
    return rows, counts


def render(rows: list[dict[str, Any]]) -> str:
    return "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument(
        "--count", type=int, default=PARAPHRASE_COUNT, help="total draws to have in the log"
    )
    sub.add_parser("build")
    sub.add_parser("check")
    a = ap.parse_args()
    if a.cmd == "generate":
        generate(a.count)
        return
    rows, counts = assemble()
    text = render(rows)
    if a.cmd == "build":
        QUESTIONS_PATH.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {len(rows)} rows to {QUESTIONS_PATH}; paraphrase attempts used "
              f"{counts['attempts']}, dropped {counts['dropped']}")  # fmt: skip
    else:
        current = QUESTIONS_PATH.read_bytes().decode("utf-8").replace("\r\n", "\n")
        if current != text:
            raise SystemExit("evals/questions.jsonl differs from a rebuild")
        print("evals/questions.jsonl matches a rebuild")


if __name__ == "__main__":
    main()
