"""Held-out conflict paragraphs (plan 3.4, AC11).

Written AFTER the conflict thresholds were committed (commit "Fix conflict thresholds on tuning
pairs"), as paragraphs added to existing documents. Each of the four pairs states one quantity in
two documents with two different values. The paragraphs were written without running the detector
on them, and nothing here was changed after seeing what the detector found.

  1. dock late-arrival grace window   KB-005 (20 minutes)      against KB-020 (30 minutes)
  2. vendor account review interval   KB-009 (30 days)         against KB-017 (90 days)
     (KB-009 also states the sensor calibration interval, 6 months, which has no counterpart)
  3. webhook retry count              KB-021 (8 times)         against KB-022 (5 times)
  4. escalation page acceptance time  KB-008 (30 minutes)      against KB-010 (15 minutes)

Rules kept: the two texts of a pair do not name each other by id or title (that would be the
look-alike case), every fact sentence sits inside one paragraph, and the added text is short
enough to stay on the page it is appended to. Fact ids use the 9x range of the document.
"""

from __future__ import annotations

from corpus.spec import Addition, Fact, Para

# ------------------------------------------------------------------ 1. dock late-arrival grace window
K5_GRACE = Fact(
    "F-KB005-91",
    "A trailer that arrives up to 20 minutes after the start of its slot still keeps the slot.",
)
K20_GRACE = Fact(
    "F-KB020-91",
    "The depot keeps a slot for a truck that checks in up to 30 minutes after the start of its "
    "booked slot.",
)

# ------------------------------------------------------------------ 2. sensor calibration and vendor review
K9_INTERVAL = Fact(
    "F-KB009-91",
    "Each sensor is calibrated again every 6 months, and sooner after a replacement.",
)
K9_VENDOR_REVIEW = Fact(
    "F-KB009-92",
    "A supplier technician's account in the sensor register is reviewed every 30 days while the "
    "calibration work lasts.",
)
K17_REVIEW = Fact(
    "F-KB017-91",
    "The review of a vendor account is held every 90 days for as long as the account stays open.",
)

# ------------------------------------------------------------------ 3. webhook retry count
K21_RETRIES = Fact(
    "F-KB021-91",
    "The sender repeats a failed delivery at most 8 times.",
)
K22_RETRIES = Fact(
    "F-KB022-91",
    "A webhook delivery that failed with a retryable code is repeated 5 times.",
)

# ------------------------------------------------------------------ 4. escalation page acceptance
K8_ACCEPT = Fact(
    "F-KB008-91",
    "The depot operations manager must accept the page for an escalated dispute within 30 minutes.",
)
K10_ACCEPT = Fact(
    "F-KB010-91",
    "A page must be accepted within 15 minutes, and the agent pages again if it is not.",
)

ADDITIONS: list[Addition] = [
    Addition(
        doc_id="KB-005",
        section_title="Late arrivals",
        blocks=(
            Para(
                f"{K5_GRACE.sentence} After that the trailer counts as late and waits for the "
                "next free door. The coordinator writes the arrival time in the scheduler so that "
                "the dock lead can see how long each trailer waited.",
                facts=(K5_GRACE,),
            ),
        ),
    ),
    Addition(
        doc_id="KB-020",
        section_title="Late arrivals and changes",
        blocks=(
            Para(
                f"{K20_GRACE.sentence} A truck that checks in later than that loses the slot, "
                "and the planner gives the door to the next truck in the queue. The carrier then "
                "books a new slot.",
                facts=(K20_GRACE,),
            ),
        ),
    ),
    Addition(
        doc_id="KB-009",
        section_title="Calibration schedule",
        blocks=(
            Para(
                f"{K9_INTERVAL.sentence} Some calibrations are done by a technician from the "
                "sensor supplier, who works under a supplier account in the sensor register. "
                f"{K9_VENDOR_REVIEW.sentence} The account is closed when the last calibration "
                "of the contract has been signed off.",
                facts=(K9_INTERVAL, K9_VENDOR_REVIEW),
            ),
        ),
    ),
    Addition(
        doc_id="KB-017",
        section_title="Review and removal",
        blocks=(
            Para(
                f"{K17_REVIEW.sentence} The sponsor writes the result of each review in the "
                "account record, and an account that has no result recorded for its last review "
                "is switched off.",
                facts=(K17_REVIEW,),
            ),
        ),
    ),
    Addition(
        doc_id="KB-021",
        section_title="Retry behaviour",
        blocks=(
            Para(
                f"{K21_RETRIES.sentence} After the last repeat has failed, the sender does not "
                "try that event again by itself. The customer can ask for the event to be sent "
                "again from the partner console once the receiver works.",
                facts=(K21_RETRIES,),
            ),
        ),
    ),
    Addition(
        doc_id="KB-022",
        section_title="Retryable codes",
        blocks=(
            Para(
                f"{K22_RETRIES.sentence} If the fifth repeat also fails, the event is given up "
                "and the console keeps the last code the receiver returned.",
                facts=(K22_RETRIES,),
            ),
        ),
    ),
    Addition(
        doc_id="KB-008",
        section_title="Escalating a dispute",
        blocks=(
            Para(
                f"{K8_ACCEPT.sentence} The agent who escalated sees in the on-call page when the "
                "manager has accepted it, and tells the customer who is now acting on the case.",
                facts=(K8_ACCEPT,),
            ),
        ),
    ),
    Addition(
        doc_id="KB-010",
        section_title="Response expectations",
        blocks=(
            Para(
                f"{K10_ACCEPT.sentence} The agent then pages the next level up and records each "
                "page in the ticket.",
                facts=(K10_ACCEPT,),
            ),
        ),
    ),
]
