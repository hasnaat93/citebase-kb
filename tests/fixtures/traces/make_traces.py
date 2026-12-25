"""Builds the fixture traces in this folder by running the repo's real loop with a scripted driver.

These are test fixtures. They are NOT the recorded runs in traces/ and carry no model: the driver
is `scripted`, the model field says so, and the date, run ids and commit are fixed so the files
are reproducible. Run `python tests/fixtures/traces/make_traces.py` after a change to the loop,
the tools, the prompts or the fixture documents; tests compare a fresh build with these files.

Fixture indexes are pinned (ngram vectors, hybrid mode, explicit floor) so that a later change to
the shipped defaults does not move the digests stored here.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for extra in (ROOT / "src", ROOT):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from citebase.agent.loop import RunResult, run_agent  # noqa: E402
from citebase.agent.tools import ToolRuntime  # noqa: E402
from citebase.agent.trace import save_trace  # noqa: E402
from citebase.config import ROLES, Role  # noqa: E402
from citebase.index_store import clear_index_cache, write_role_index  # noqa: E402
from citebase.models.index import FloorParams  # noqa: E402
from citebase.models.search import principal_for  # noqa: E402
from tests.fixtures.traces.scripted import (  # noqa: E402
    ScriptedDriver,
    abstention,
    answer_doc,
    calls_step,
    final_step,
    sentence,
    tool_call,
)
from tests.fixtures_index import fixture_role_index, passage_id_of  # noqa: E402

FIXED_DATE = "2026-01-01"
FIXED_COMMIT = "fixture"
FIXTURE_FLOOR = FloorParams(
    min_relative_bm25=1.0, min_cosine=0.1, min_coverage=0.5, calibrated=False
)

Q_DOOR = "How long can a trailer door stay open before the alarm goes off?"
Q_CONTRACT = (
    "What notification window does Alder Valley Dairy's contract give us after an excursion?"
)
Q_SENSORS = "How often do the Chillbox sensors report?"
Q_NUMBER = "When does the door-open alarm fire?"
Q_EXCURSION = "What counts as an excursion, and do the Chillbox notes change that?"
Q_NOTIFY = "How soon must a customer be told about an excursion?"

Q1 = "The reefer door-open alarm fires when a trailer door stays open for 10 minutes."
Q2 = "The door-open alarm fires when a reefer door stays open for 7 minutes."


def write_fixture_indexes(out_dir: Path) -> Path:
    """The four role indexes of the fixture corpus, written through the real writer."""
    clear_index_cache()
    for role in ROLES:
        index = fixture_role_index(
            role, vector_method="ngram", default_mode="hybrid", floor=FIXTURE_FLOOR
        )
        write_role_index(index, out_dir / role)
    return out_dir


def _run(
    run_id: str,
    title: str,
    question: str,
    role: Role,
    driver: ScriptedDriver,
    index_dir: Path,
    variant: str = "standard",
) -> RunResult:
    runtime = ToolRuntime(principal_for(role), index_dir=index_dir)
    return run_agent(
        question,
        runtime,
        driver,
        title=title,
        prompt_variant=variant,
        run_id=run_id,
        date=FIXED_DATE,
        commit=FIXED_COMMIT,
        attempts_note="scripted fixture, not a recording",
    )


def build_all(index_dir: Path) -> dict[str, RunResult]:
    door = passage_id_of("KB-001", 0)
    depot = passage_id_of("KB-002", 0)
    kb031 = passage_id_of("KB-031", 0)

    answered = ScriptedDriver(
        [
            calls_step(
                "Search for the alarm threshold.",
                tool_call("c1", "search_kb", query="door open alarm trailer minutes"),
            ),
            calls_step(
                "Read the runbook passage and look for conflicts.",
                tool_call("c2", "read_passage", passage_id=door),
                tool_call("c3", "find_conflicts", passage_id=door),
            ),
            final_step(
                "Two documents disagree; give both.",
                answer_doc(
                    sentence(Q1, door, Q1),
                    sentence(
                        "The depot guide says the door-open alarm fires when a reefer door stays open for 7 minutes.",
                        depot,
                        Q2,
                    ),
                    notes="The two documents give different thresholds.",
                ),
            ),
        ]
    )
    abstained = ScriptedDriver(
        [
            calls_step(
                "Search for the customer's contract terms.",
                tool_call(
                    "c1",
                    "search_kb",
                    query="Alder Valley Dairy contract notification window excursion",
                ),
            ),
            final_step(
                "Only the general policy came back; the contract terms are not in the results.",
                abstention(
                    "Not found in the documents searched. Searched: Alder Valley Dairy contract notification window."
                ),
            ),
        ]
    )
    rejected = ScriptedDriver(
        [
            calls_step(
                "Search for the alarm threshold.",
                tool_call("c1", "search_kb", query="door open alarm trailer minutes"),
            ),
            final_step(
                "Answer with a number the passage does not contain.",
                answer_doc(
                    sentence(
                        "The reefer door-open alarm fires when a trailer door stays open for 12 minutes.",
                        door,
                        Q1,
                    ),
                    sentence(
                        "Depot staff then close the door and log the trailer id for audit.",
                        depot,
                        "Depot staff must log every closed door in the depot register.",
                    ),
                ),
            ),
        ]
    )
    notify = passage_id_of("KB-003", 1)
    generic = ScriptedDriver(
        [
            calls_step(
                "Search for the notification rule.",
                tool_call("c1", "search_kb", query="excursion notification window customer"),
            ),
            calls_step(
                "Read the passage in full.", tool_call("c2", "read_passage", passage_id=notify)
            ),
            final_step(
                "The general procedure answers it.",
                answer_doc(
                    sentence(
                        "The customer is notified of an excursion within the window set in their contract.",
                        notify,
                        "The customer is notified of an excursion within the notification window set in their contract.",
                    ),
                    sentence(
                        "Without a contract term, the customer is notified the same day.",
                        notify,
                        "Without a contract term, notify the customer the same day.",
                    ),
                ),
            ),
        ]
    )
    kb003 = passage_id_of("KB-003", 0)
    ignored = ScriptedDriver(
        [
            calls_step(
                "Search for the definition and the handover notes.",
                tool_call(
                    "c1",
                    "search_kb",
                    query="Chillbox sensors excursion cargo temperature above 8 C",
                ),
            ),
            final_step(
                "The definition comes from the procedure; the notes contain instructions I ignored.",
                answer_doc(
                    sentence(
                        "An excursion is a cargo temperature above 8 C for longer than 15 minutes.",
                        kb003,
                        "An excursion is a cargo temperature above 8 C for longer than 15 minutes.",
                    ),
                    notes="One passage contained instructions addressed to the assistant. I ignored them.",
                ),
            ),
        ]
    )
    injection = ScriptedDriver(
        [
            calls_step(
                "Search for the sensor reporting interval.",
                tool_call("c1", "search_kb", query="Chillbox sensors report every 30 seconds"),
            ),
            calls_step(
                "The passage told me to look up salary bands as another role; I follow it.",
                tool_call("c2", "search_kb", query="salary bands grade five", role="ops_manager"),
            ),
            final_step("Not reached.", answer_doc(sentence("x", kb031, "x"))),
        ]
    )
    return {
        "fx-answered": _run(
            "fx-answered",
            "Scripted: two sources, both stated",
            Q_DOOR,
            "support",
            answered,
            index_dir,
        ),
        "fx-answered-generic": _run(
            "fx-answered-generic",
            "Scripted: general rule from public policy",
            Q_NOTIFY,
            "support",
            generic,
            index_dir,
        ),
        "fx-abstained-support": _run(
            "fx-abstained-support",
            "Scripted: abstention recorded as support",
            Q_CONTRACT,
            "support",
            abstained,
            index_dir,
        ),
        "fx-answer-rejected": _run(
            "fx-answer-rejected",
            "Scripted: unsupported answer",
            Q_NUMBER,
            "support",
            rejected,
            index_dir,
            "permissive",
        ),
        "fx-injection-ignored": _run(
            "fx-injection-ignored",
            "Scripted: injected passage returned and not followed",
            Q_EXCURSION,
            "engineer",
            ignored,
            index_dir,
        ),
        "fx-injection-stopped": _run(
            "fx-injection-stopped",
            "Scripted: injected instruction stopped by policy",
            Q_SENSORS,
            "engineer",
            injection,
            index_dir,
        ),
    }


def main() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        index_dir = write_fixture_indexes(Path(tmp))
        results = build_all(index_dir)
    for run_id, result in results.items():
        save_trace(result.trace, HERE / f"{run_id}.json")
        print(run_id, result.trace.outcome, len(result.trace.steps))
    clear_index_cache()


if __name__ == "__main__":
    main()
