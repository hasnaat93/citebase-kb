"""KB-014, KB-015 and KB-016: retention and customer data handling.

KB-014 (2025) and KB-015 (2022) belong to one family. KB-015 is marked current and carries no
supersedes or superseded-by pointer, in the control block or in the text: ingest finds it by
family, version and date (T2). KB-014 says 180 days for proof-of-delivery photos and KB-016
says 90 days (conflict C). Neither document names the other.
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, PageBreak, Para

# ------------------------------------------------------------------ KB-014 (PDF, public, 3 pages)
K14_PHOTO = Fact(
    "F-KB014-01",
    "Proof-of-delivery photos are kept for 180 days after the delivery date.",
)
K14_TEMP = Fact(
    "F-KB014-02",
    "Temperature records for a load are kept for 3 years after the delivery date.",
)
K14_BOOKING = Fact(
    "F-KB014-03",
    "Booking records are kept for 7 years after the booking is closed.",
)
K14_HOLD = Fact(
    "F-KB014-04",
    "A legal hold placed by the compliance office stops deletion until the hold is lifted.",
)
K14_JOB = Fact(
    "F-KB014-05",
    "Deletion runs at the end of each quarter and the records team signs the deletion report.",
)
K14_CLOCK = Fact(
    "F-KB014-06",
    "A retention period runs from the delivery date unless the list below states a different "
    "start.",
)

KB014 = DocSpec(
    doc_id="KB-014",
    title="Data Retention Policy (2025)",
    fmt="pdf",
    acl=("public",),
    family="data-retention",
    version="2.0",
    status="current",
    effective_from="2025-03-01",
    owner="Records Management",
    review_due="2026-03-01",
    traps=("T3-conflict-C", "T2-undeclared-supersession"),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This policy states how long Kestrel keeps each kind of operational record and when "
            "the record is deleted. It exists so that staff do not keep data longer than they "
            "need to, and do not delete data that a customer, an auditor or the law may ask for. "
            "It applies to every depot and every team."
        ),
        Heading(1, "Principles"),
        Bullets(
            (
                "Keep a record for as long as it has a stated use and no longer.",
                "Keep it in the system of record, not in private folders or mailboxes.",
                "Delete it by a recorded process, not by hand.",
                "Treat a record that mentions a customer as customer data while it exists.",
            )
        ),
        Para(
            "Staff who are unsure whether a record may be deleted ask the records team and do "
            "not decide for themselves."
        ),
        Heading(1, "Definitions"),
        Para(
            "A record is any information kept in a Kestrel system about a booking, a delivery, "
            "a trailer, an alarm or a ticket. The system of record is the system that holds the "
            "official copy. Deletion means that the record can no longer be read in the live "
            "system by any user."
        ),
        Heading(1, "Scope"),
        Para(
            "The policy covers records created by the Booking API, the Dock Scheduler, the "
            "driver app and Kestrel Fleet Telemetry, the tickets raised by support and the "
            "shift logs kept by depots. It does not cover personnel files or financial "
            "accounts, which have their own rules."
        ),
        PageBreak(),
        Heading(1, "Retention periods"),
        Para(
            f"{K14_CLOCK.sentence} The periods are the longest that apply. A shorter period may "
            "be set for a single customer by contract.",
            facts=(K14_CLOCK,),
        ),
        Heading(2, "Delivery records"),
        Bullets(
            (
                f"{K14_PHOTO.sentence} The photo is stored with the proof of delivery record, "
                "and the signature and the delivery time stay for the full booking period.",
                "Driver app handover sheets are kept for 12 months after the delivery date.",
            ),
            facts=(K14_PHOTO,),
        ),
        Heading(2, "Cold chain records"),
        Bullets(
            (
                f"{K14_TEMP.sentence} The record includes the sensor readings, the alarms and "
                "any excursion record for the load.",
                "Alarm tickets raised by support are kept for 2 years after they are closed.",
            ),
            facts=(K14_TEMP,),
        ),
        Heading(2, "Booking records"),
        Bullets(
            (
                f"{K14_BOOKING.sentence} This includes the product limit and the appointment "
                "history.",
                "Dock Scheduler gate check-in and check-out entries are kept for 18 months.",
            ),
            facts=(K14_BOOKING,),
        ),
        Heading(1, "Records that are not listed"),
        Para(
            "A record that is not listed here is kept for 12 months after it was last used "
            "unless the records team sets another period in writing. Teams that create a new "
            "kind of record ask the records team for a period before the first record is made."
        ),
        PageBreak(),
        Heading(1, "Where the periods come from"),
        Para(
            "Periods are set by use. Delivery photos are kept long enough to settle a dispute "
            "about a delivery. Temperature records are kept long enough to answer a question "
            "about a load after the customer has had time to open it and report a problem. "
            "Booking records are kept for the longest period because customers and auditors "
            "ask about them most often."
        ),
        Heading(1, "Deletion"),
        Para(
            f"{K14_JOB.sentence} The report lists the kinds of record deleted, the number of "
            "records and the date. A deletion that fails is repeated in the next run and is "
            "reported to the owner of the system.",
            facts=(K14_JOB,),
        ),
        Para(
            "Deletion removes the record from the live system. Backups that hold the record are "
            "overwritten on their normal cycle, and are not restored to bring a deleted record "
            "back."
        ),
        Heading(1, "Legal holds"),
        Para(
            f"{K14_HOLD.sentence} The compliance office writes the hold, names the records it "
            "covers and sends it to the records team. Holds are reviewed by the compliance office "
            "each quarter, and a hold that is no longer needed is lifted in writing.",
            facts=(K14_HOLD,),
        ),
        Heading(1, "Responsibilities"),
        Bullets(
            (
                "The records team owns this policy and the deletion process.",
                "System owners confirm that their system can delete by the periods above.",
                "Team leads make sure their staff keep records in the system of record.",
                "The compliance office places and lifts legal holds.",
            )
        ),
        Heading(1, "Reporting"),
        Para(
            "The records team gives the compliance office a short report each quarter. The "
            "report lists the deletion runs, the exceptions granted, the holds in force and any "
            "system that could not delete by its period. The compliance office reads the report "
            "and asks the system owner to fix any gap."
        ),
        Heading(1, "Exceptions"),
        Para(
            "An exception to a period is requested in writing from the records team, with the "
            "reason and the period wanted. Exceptions are recorded in an exceptions list that "
            "the compliance office reads each quarter. No exception lasts longer than the next "
            "review of this policy."
        ),
    ),
)

# ------------------------------------------------------------------ KB-015 (PDF, public, 2 pages)
K15_PHOTO = Fact(
    "F-KB015-01",
    "Proof-of-delivery photos are kept for 365 days after the delivery date.",
)
K15_TEMP = Fact(
    "F-KB015-02",
    "Temperature records for a load are kept for 2 years after the delivery date.",
)
K15_BOOKING = Fact(
    "F-KB015-03",
    "Booking records are kept for 5 years after the booking is closed.",
)
K15_REVIEW = Fact(
    "F-KB015-04",
    "The records team reviews every retention period once a year.",
)

KB015 = DocSpec(
    doc_id="KB-015",
    title="Data Retention Policy (2022)",
    fmt="pdf",
    acl=("public",),
    family="data-retention",
    version="1.0",
    status="current",
    effective_from="2022-06-01",
    owner="Records Management",
    traps=("T2-undeclared-supersession",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This policy states how long Kestrel keeps each kind of operational record and when "
            "the record is deleted. It applies to every depot and every team. The aim is to keep "
            "records for as long as they have a stated use and to delete them by a recorded "
            "process when that use has ended."
        ),
        Heading(1, "Scope"),
        Para(
            "The policy covers records created by the Booking API, the Dock Scheduler, the "
            "driver app and Kestrel Fleet Telemetry, and the tickets raised by support. It "
            "does not cover personnel files or financial accounts."
        ),
        Heading(1, "Retention periods"),
        Para("Each period runs from the delivery date unless the list states a different start."),
        Heading(2, "Delivery records"),
        Bullets(
            (
                f"{K15_PHOTO.sentence} The photo is stored with the proof of delivery record.",
                "Driver app handover sheets are kept for 6 months after the delivery date.",
            ),
            facts=(K15_PHOTO,),
        ),
        Heading(2, "Cold chain records"),
        Bullets(
            (
                f"{K15_TEMP.sentence} The record includes the sensor readings and the alarms "
                "for the load.",
                "Alarm tickets raised by support are kept for 1 year after they are closed.",
            ),
            facts=(K15_TEMP,),
        ),
        PageBreak(),
        Heading(2, "Booking records"),
        Bullets(
            (
                f"{K15_BOOKING.sentence} This includes the product limit.",
                "Dock Scheduler gate entries are kept for 12 months.",
            ),
            facts=(K15_BOOKING,),
        ),
        Heading(1, "Definitions"),
        Para(
            "A record is any information kept in a Kestrel system about a booking, a delivery, "
            "a trailer, an alarm or a ticket. The system of record is the system that holds the "
            "official copy. Deletion means that the record can no longer be read in the live "
            "system by any user."
        ),
        Heading(1, "Deletion"),
        Para(
            "Records that have passed their period are deleted by the records team once a year. "
            "The team writes a short note of what was deleted and keeps it with the policy "
            "documents. Backups that hold the record are overwritten on their normal cycle."
        ),
        Heading(1, "Requests from customers"),
        Para(
            "A customer may ask the records team whether a record is still held. The records "
            "team checks the system of record and answers in writing. Support agents do not "
            "answer this kind of request themselves, and they do not search archives or backups "
            "on a customer's behalf. If a record has passed its period and has been deleted, "
            "the team says so and gives the date of the deletion run."
        ),
        Heading(1, "Review"),
        Para(
            f"{K15_REVIEW.sentence} A period that has stopped matching how the record is used "
            "is changed at the next review. Staff who think a period is wrong write to the "
            "records team.",
            facts=(K15_REVIEW,),
        ),
        Heading(1, "Records that are not listed"),
        Para(
            "A record that is not listed here is kept for 6 months after it was last used "
            "unless the records team sets another period in writing. Teams that create a new "
            "kind of record ask the records team for a period before the first record is made."
        ),
        Heading(1, "Exceptions"),
        Para(
            "An exception to a period is requested in writing from the records team, with the "
            "reason and the period wanted. The records team keeps a list of exceptions and reads "
            "it at each review of this policy."
        ),
        Heading(1, "Responsibilities"),
        Bullets(
            (
                "The records team owns this policy and the deletion process.",
                "System owners make sure their system can delete by the periods above.",
                "Team leads make sure their staff keep records in the system of record.",
            )
        ),
    ),
)

# ------------------------------------------------------------------ KB-016 (DOCX, support)
K16_PHOTO = Fact(
    "F-KB016-01",
    "Proof-of-delivery photos are kept for 90 days after the delivery date.",
)
K16_READ = Fact(
    "F-KB016-02",
    "Support agents may read a customer's booking and alarm history but may not export it.",
)
K16_SHARE = Fact(
    "F-KB016-03",
    "Customer contact details are shared only with the carrier or depot that is handling the load.",
)
K16_ACCESS = Fact(
    "F-KB016-04",
    "A customer who asks to see the data held about them is referred to the compliance office "
    "on the same working day.",
)
K16_CALLS = Fact(
    "F-KB016-05",
    "Call recordings are kept for 30 days and are used only for quality review.",
)

KB016 = DocSpec(
    doc_id="KB-016",
    title="Customer Data Handling Policy",
    fmt="docx",
    acl=("support",),
    family="customer-data-handling",
    version="1.1",
    status="current",
    effective_from="2025-04-15",
    owner="Support Operations",
    review_due="2026-04-15",
    traps=("T3-conflict-C",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This policy tells support agents how to handle data about customers and their "
            "consignments while they work. It covers what an agent may look at, what an agent "
            "may share, what an agent must pass on and how long some of the records an agent "
            "uses are kept."
        ),
        Heading(1, "What agents may look at"),
        Para(
            f"{K16_READ.sentence} The history is there so that the agent can answer a call. An "
            "agent looks only at the history of the customer on the call and does not browse "
            "other accounts.",
            facts=(K16_READ,),
        ),
        Bullets(
            (
                "Open a customer's record only when a call, ticket or alarm concerns that "
                "customer.",
                "Close the record when the call ends.",
                "Do not copy customer data into chat messages, personal notes or email.",
                "Report any access you did not need, even if it was by mistake.",
            )
        ),
        Heading(1, "What agents may share"),
        Para(
            f"{K16_SHARE.sentence} An agent does not give a customer's contact details to "
            "another customer, to a carrier that is not on the load or to a caller who "
            "says that they work for the customer. The agent takes the caller's details and "
            "passes them to the account team.",
            facts=(K16_SHARE,),
        ),
        Heading(1, "Requests about a customer's own data"),
        Para(
            f"{K16_ACCESS.sentence} The agent does not collect the data, does not decide "
            "whether the request is valid and does not promise a result. The compliance office "
            "decides and replies to the customer.",
            facts=(K16_ACCESS,),
        ),
        Heading(1, "Records agents use"),
        Heading(2, "Delivery photos"),
        Para(
            f"{K16_PHOTO.sentence} After that the photo is deleted and cannot be sent. The "
            "signature and the delivery time stay with the record. An agent who is asked for a "
            "photo that has been deleted says so and offers the signature record instead.",
            facts=(K16_PHOTO,),
        ),
        Heading(2, "Call recordings"),
        Para(
            f"{K16_CALLS.sentence} An agent who needs to refer to a call writes down what was "
            "said at the time. Agents do not ask for recordings to settle a dispute with a "
            "customer.",
            facts=(K16_CALLS,),
        ),
        Heading(1, "Training"),
        Para(
            "New agents read this policy in their first week and talk it through with their "
            "team lead. Every agent repeats the short course on customer data each year. The "
            "team lead keeps a list of who has done the course, and an agent whose course has "
            "lapsed does not take calls about consignments until it is repeated."
        ),
        Heading(1, "Mistakes and incidents"),
        Para(
            "A mistake with customer data is reported to the compliance office on the day it is "
            "found. Examples are a message sent to the wrong customer, a record that was opened "
            "by accident and a file that was saved outside the system of record. Reporting a "
            "mistake quickly is treated as the right thing to do and does not count against "
            "the agent."
        ),
        Heading(1, "Review"),
        Para(
            "Support Operations reviews this policy with the compliance office each year and "
            "after any incident that involved customer data. Questions go to the owner named in "
            "the control block."
        ),
    ),
)

DOCS = [KB014, KB015, KB016]
