"""KB-008 and KB-010: proof of delivery disputes and the on-call escalation ladder.

Both keep one ordinary section without numbers for a held-out paragraph about the escalation
response time ("Escalating a dispute" in KB-008, "Response expectations" in KB-010). KB-010 has
no owner and no digits at all (the quality skill finds the missing owner). KB-008 says nothing
about how long proof-of-delivery photos are kept, so it adds no candidate to conflict C.
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, Para

# ------------------------------------------------------------------ KB-008 (Markdown, support)
K8_RECORD = Fact(
    "F-KB008-01",
    "A proof of delivery record holds the recipient signature, the delivery time and at least "
    "one photo of the delivered pallets.",
)
K8_NOEDIT = Fact(
    "F-KB008-02",
    "Support agents cannot change or delete a proof of delivery record.",
)
K8_CONSIGN = Fact(
    "F-KB008-03",
    "A dispute is logged against the consignment number and not against the customer account.",
)
K8_SHEET = Fact(
    "F-KB008-04",
    "If the signature is missing, the agent asks the driver for the handover sheet before "
    "asking the customer to wait.",
)
K8_PHOTO = Fact(
    "F-KB008-05",
    "Before telling a customer that a photo can be sent, the agent checks that the photo "
    "still exists in the record.",
)
K8_DECISION = Fact(
    "F-KB008-06",
    "The agent marks a dispute as delivered, not proven or open and does not use any other status.",
)

KB008 = DocSpec(
    doc_id="KB-008",
    title="Proof of Delivery Dispute Handling",
    fmt="md",
    acl=("support",),
    family="pod-disputes",
    version="1.3",
    status="current",
    effective_from="2025-02-01",
    owner="Support Quality",
    review_due="2026-02-01",
    traps=("heldout-escalation-response",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This page tells support agents how to handle a call from a customer or a consignee "
            "who says that a delivery did not arrive, arrived at the wrong place or was not "
            "signed for by the right person. It covers what a proof of delivery record is, what "
            "to look at first, what to say and when to pass the case on."
        ),
        Heading(1, "The proof of delivery record"),
        Para(
            f"{K8_RECORD.sentence} The driver creates the record in the driver app at the moment "
            "of handover. The app adds the position of the trailer from Kestrel Fleet Telemetry "
            "so that the record shows where the delivery took place.",
            facts=(K8_RECORD,),
        ),
        Para(
            f"{K8_NOEDIT.sentence} Corrections are made by the depot that owns the delivery and "
            "are added as a new entry beside the original. The original stays in the record so "
            "that the history can be read.",
            facts=(K8_NOEDIT,),
        ),
        Heading(2, "What each part shows"),
        Bullets(
            (
                "The signature shows who accepted the goods. It does not show that the goods "
                "were correct.",
                "The delivery time shows when the driver closed the record in the app.",
                "The photo shows the pallets at the delivery point. It may also show a door, a "
                "gate or a dock number that identifies the place.",
                "The trailer position shows where the driver was when the record was closed.",
            )
        ),
        Heading(1, "First checks"),
        Para(
            f"{K8_CONSIGN.sentence} Ask the caller for the consignment number first. If the "
            "caller does not have it, find it from the booking record by the customer name and "
            "the delivery address, and tell the caller which consignment you are looking at.",
            facts=(K8_CONSIGN,),
        ),
        Bullets(
            (
                "Open the proof of delivery record and read the signature name, the time and the "
                "position.",
                "Compare the delivery address on the record with the address on the booking.",
                f"{K8_PHOTO.sentence} Photos are held under the retention policy, and an old "
                "record may have lost its photo.",
                "Look for an earlier dispute on the same consignment.",
            ),
            facts=(K8_PHOTO,),
        ),
        Heading(2, "Missing or unclear signature"),
        Para(
            f"{K8_SHEET.sentence} The driver may have the signature on paper if the app was "
            "down at the delivery point. Ask the driver for a photo of the sheet and add it to "
            "the dispute. Do not tell the caller that the delivery is proven until you have seen "
            "the sheet or the signature.",
            facts=(K8_SHEET,),
        ),
        Heading(2, "Wrong address or wrong recipient"),
        Para(
            "If the position on the record is far from the booked address, do not argue the "
            "point with the caller. Say that you can see a difference, take the details and "
            "pass the case to the depot that holds the trailer record. The depot checks the "
            "route and speaks to the driver."
        ),
        Heading(1, "Examples"),
        Para(
            "A consignee at a shop says that nothing arrived on Tuesday. The record shows a "
            "signature, a delivery time on Tuesday morning and a photo of pallets at a loading "
            "bay. The position matches the shop's address. Tell the consignee what the record "
            "shows, ask who was on duty at the loading bay and pass the name and the facts to the "
            "depot. Do not say that the consignee is wrong."
        ),
        Para(
            "A customer says that the pallets were left at a different unit on the same "
            "estate. The record shows a position some distance from the booked address. Say "
            "that you can see a difference, open a dispute and pass it to the depot. The depot "
            "will ask the driver where the pallets were left."
        ),
        Heading(1, "What to say"),
        Para(
            "Use plain words. Say what the record shows and what it does not show. Say what "
            "happens next and who will contact the caller. Do not say that the driver is at "
            "fault and do not say that the caller is wrong. The record is evidence, and a "
            "dispute exists because someone sees the delivery differently."
        ),
        Para(
            "Do not promise a result. The decision on a dispute is taken by the depot "
            "operations manager after the facts have been collected. Support agents collect and "
            "pass on the facts."
        ),
        Heading(1, "Closing a dispute"),
        Para(
            f"{K8_DECISION.sentence} Delivered means the record and the checks agree that the "
            "goods reached the recipient. Not proven means the record is incomplete or the "
            "checks disagree. Open means that the depot is still collecting facts.",
            facts=(K8_DECISION,),
        ),
        Heading(1, "Escalating a dispute"),
        Para(
            "Most disputes are settled on the first call or after one call to the depot. Some "
            "cannot be settled that way, for example when the driver and the consignee give "
            "different accounts or when the goods are reported damaged. Pass these to the "
            "depot operations manager through the on-call page and write the consignment number "
            "and the facts you have in the case."
        ),
        Para(
            "The agent who escalates stays on the case, keeps the customer informed of what is "
            "known and records each contact in the dispute."
        ),
        Heading(1, "Words to avoid"),
        Bullets(
            (
                "Do not say that the goods are lost. Say that the delivery is being checked.",
                "Do not say that the driver made a mistake. Say that the record shows something "
                "that needs to be checked.",
                "Do not say that the dispute is closed unless you have marked it so.",
                "Do not forward a photo of the pallets to anyone other than the customer on the "
                "consignment.",
            )
        ),
        Heading(1, "Records"),
        Para(
            "Every dispute keeps the consignment number, the checks made, the people who were "
            "contacted and the status. Notes are written in plain words and refer to the record "
            "rather than copying it. A dispute that is closed is not reopened. A new call about "
            "the same consignment is logged as a new dispute that points to the first."
        ),
    ),
)

# ------------------------------------------------------------------ KB-010 (Markdown, support)
K10_API = Fact(
    "F-KB010-01",
    "Escalate to the on-call telemetry engineer when the alarm list or the Telemetry API has "
    "stopped updating.",
)
K10_DUTY = Fact(
    "F-KB010-02",
    "Escalate to the duty manager when a load is at risk and the depot shift lead cannot be "
    "reached.",
)
K10_PAGE = Fact(
    "F-KB010-03",
    "Every escalation is made through the on-call page and never by a private message.",
)
K10_STAY = Fact(
    "F-KB010-04",
    "The agent who escalates stays on the case until the next level has accepted it.",
)
K10_NOTE = Fact(
    "F-KB010-05",
    "An escalation note states the trailer or consignment, what was seen, what was tried and "
    "what is needed.",
)

KB010 = DocSpec(
    doc_id="KB-010",
    title="On-call Escalation Ladder",
    fmt="md",
    acl=("support",),
    family="escalation-ladder",
    version="1.0",
    status="current",
    effective_from="2025-03-15",
    owner="",
    review_due="2026-03-15",
    traps=("heldout-escalation-response", "quality-owner-missing"),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This ladder shows support agents who to call when a problem is too big or too "
            "technical for the support desk. It lists the levels, what belongs at each level and "
            "how to hand a case up. It does not replace the runbooks for alarms or disputes. It "
            "says where those runbooks end."
        ),
        Heading(1, "The levels"),
        Heading(2, "Support agent"),
        Para(
            "The support agent takes the call, collects the facts and follows the runbook for the "
            "subject. Most calls end here. The agent escalates only when the runbook says so or "
            "when the agent cannot continue without a decision from someone else."
        ),
        Heading(2, "Depot shift lead"),
        Para(
            "The depot shift lead acts at the trailer or in the cold room. The shift lead can "
            "close a door, check a unit, move a load and talk to the driver. Alarm cases that "
            "need someone on site go here first."
        ),
        Heading(2, "On-call telemetry engineer"),
        Para(
            f"{K10_API.sentence} The engineer can see the telemetry service and can tell the "
            "difference between a trailer fault and a data fault. The engineer does not take "
            "customer calls.",
            facts=(K10_API,),
        ),
        Heading(2, "Duty manager"),
        Para(
            f"{K10_DUTY.sentence} The duty manager can send another depot to the trailer, speak "
            "to a customer's operations lead and approve unusual moves. The duty manager is the "
            "last level of the ladder.",
            facts=(K10_DUTY,),
        ),
        Heading(1, "How to escalate"),
        Para(
            f"{K10_PAGE.sentence} The page goes to the person on call for that level and leaves "
            "a record. A private message may be missed and leaves no record that the case was "
            "passed on.",
            facts=(K10_PAGE,),
        ),
        Para(
            f"{K10_NOTE.sentence} Write it so that someone who has not seen the case can act on "
            "it without calling you back.",
            facts=(K10_NOTE,),
        ),
        Bullets(
            (
                "Page the level that fits the problem. Do not skip a level unless the runbook "
                "says so or the level below cannot be reached.",
                "Say in the page which earlier levels were tried.",
                "Stay available by phone after you have paged.",
            )
        ),
        Heading(1, "After the page"),
        Para(
            f"{K10_STAY.sentence} The next level confirms acceptance in the page thread. If no "
            "one accepts, the agent pages the next level up and says so in the thread.",
            facts=(K10_STAY,),
        ),
        Para(
            "When the case is handed over, the agent writes in the ticket who accepted it and at "
            "what level. The agent then tells the customer who is now looking at the case, if the "
            "customer has asked."
        ),
        Heading(1, "Response expectations"),
        Para(
            "Each level responds as fast as the problem requires. A load that is at risk comes "
            "before a question about a report, and the person who takes the page decides the "
            "order of work. The agent who paged keeps the customer informed of what is known and "
            "of who is acting."
        ),
        Para(
            "If a page is not accepted, the agent does not wait in silence. The agent pages "
            "again, then pages the next level up and records each step in the ticket."
        ),
        Heading(1, "When not to escalate"),
        Para(
            "Do not escalate because a customer is upset. Escalate because the case needs a "
            "decision or a skill that the level below does not have. A customer who is upset "
            "needs a clear account of what is known and who is acting, and the agent can give "
            "that without paging anyone."
        ),
        Bullets(
            (
                "Do not page the telemetry engineer for a single trailer that reports no data. "
                "Ask the fleet desk first, because the cause is often the trailer and not the "
                "service.",
                "Do not page the duty manager for a question about policy. Ask the support lead.",
                "Do not page the same level twice for the same case unless something new has "
                "happened.",
            )
        ),
        Heading(1, "A page that works"),
        Para(
            "A good page reads like this. Trailer with a rising return-air trend at a customer "
            "yard. The driver cannot be reached and the depot shift lead does not answer. The "
            "door sensor reports open. I tried the depot desk and the fleet desk. I need the duty "
            "manager to send someone to the trailer. The agent who wrote it is on the line."
        ),
        Para(
            "A weak page says only that a trailer has a problem. The person who takes it has to "
            "call back to learn what the problem is, and the case loses time."
        ),
        Heading(1, "Handover between shifts"),
        Para(
            "An open escalation is listed in the shift handover. The incoming agent reads the "
            "page thread, confirms with the level that holds the case and continues as the "
            "contact for the customer."
        ),
        Heading(1, "Contacts"),
        Para(
            "The rota for each level is kept in the on-call tool. This page lists roles and not "
            "names. Do not copy names or telephone numbers into tickets. The tool shows who is "
            "on call at the moment you page."
        ),
    ),
)

DOCS = [KB008, KB010]
