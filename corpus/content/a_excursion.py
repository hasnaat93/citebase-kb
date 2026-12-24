"""KB-003, KB-004 and KB-012: the temperature excursion family.

KB-003 (v3, current) supersedes KB-004 (v2, superseded), declared on both sides. The excursion
limit is 20 minutes in v3 and 30 minutes in v2 (numeric trap T7). KB-012 states a stricter limit
for pharma loads, explains why and names KB-003, so it is a look-alike and not a conflict (L1).
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, PageBreak, Para

# ------------------------------------------------------------------ KB-003 (PDF, public, 3 pages)
K3_DEFINITION = Fact(
    "F-KB003-01",
    "A temperature excursion is any period in which product temperature stays outside its limit "
    "for more than 20 minutes without a break.",
)
K3_DOOR = Fact(
    "F-KB003-02",
    "A door-open alarm on its own is not an excursion, because the alarm reports the state of a "
    "door and not the temperature of the product.",
)
K3_CLOCK = Fact(
    "F-KB003-03",
    "The excursion clock starts when a load sensor first reads outside the product limit and "
    "stops when it reads inside the limit again.",
)
K3_NOTIFY = Fact(
    "F-KB003-04",
    "The time within which a customer must be told about an excursion follows the customer's "
    "own agreed terms, and this procedure does not restate them.",
)
K3_DECISION = Fact(
    "F-KB003-05",
    "The quality team decides whether product is released, held or rejected after an excursion.",
)
K3_SENSOR = Fact(
    "F-KB003-06",
    "Product temperature is taken from the load sensors and not from the return-air sensor.",
)
K3_RECORD = Fact(
    "F-KB003-07",
    "The shift lead files the excursion record before the end of the shift in which the "
    "excursion was confirmed.",
)

KB003 = DocSpec(
    doc_id="KB-003",
    title="Temperature Excursion Procedure v3 (2025)",
    fmt="pdf",
    acl=("public",),
    family="temperature-excursion",
    version="3.0",
    status="current",
    effective_from="2025-03-01",
    owner="Cold Chain Quality",
    review_due="2026-03-01",
    supersedes=("KB-004",),
    traps=("T1-declared-supersession", "T7-numeric"),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This procedure tells depot staff, support agents and the quality team when a change "
            "in product temperature becomes a temperature excursion, who acts and what must be "
            "recorded. It replaces the earlier version of the procedure for every load handled "
            "from the date shown in the control block. Pharma loads follow the additional rules "
            "in the pharma handling guide."
        ),
        Para(
            "The aim is one shared definition. When two people look at the same temperature "
            "record they should reach the same answer, whichever depot or team they work for. "
            "A shared definition also means that customers hear the same thing from every "
            "depot and from the support desk."
        ),
        Heading(1, "Scope and roles"),
        Para(
            "The procedure covers every refrigerated and frozen load carried in a Kestrel reefer "
            "trailer or stored in a Kestrel cold room. It does not cover ambient loads."
        ),
        Bullets(
            (
                "The depot shift lead confirms an excursion from the telemetry record and opens "
                "the excursion record.",
                "The support agent answers customer calls and passes facts to the shift lead "
                "and to the account team. Support agents do not confirm excursions.",
                "The quality team reviews every confirmed excursion and decides what happens to "
                "the product.",
                "The account team holds the agreed terms of each customer and carries out "
                "customer notification.",
            )
        ),
        Heading(1, "Why a written definition"),
        Para(
            "Before a written definition existed, one depot treated every alarm as a spoiled "
            "load while another treated almost none as a problem. Customers noticed, and so did "
            "the quality team. A definition that rests on the temperature of the product, "
            "measured the same way everywhere, removes most of that difference."
        ),
        Heading(1, "Terms used"),
        Para(
            "Product limit means the temperature band printed on the booking record for the "
            "load. Load sensor means a probe inside the load space. Return-air sensor means the "
            "probe in the airflow returning to the cooling unit. Confirmed means that the shift "
            "lead has read the record and agrees that the definition below is met."
        ),
        PageBreak(),
        Heading(1, "What counts as an excursion"),
        Heading(2, "Definition"),
        Para(
            f"{K3_DEFINITION.sentence} A short reading outside the limit that returns inside "
            "the limit is a deviation. Deviations are logged by telemetry and reviewed in the "
            "weekly quality report. They do not start the excursion process.",
            facts=(K3_DEFINITION,),
        ),
        Heading(2, "Alarms that are not excursions"),
        Para(
            f"{K3_DOOR.sentence} Staff often ask whether an open door must be treated as a "
            "warm load. It must not. The door alarm is a reason to look at the temperature "
            "record, and the definition above is then applied to the record. A door that stayed "
            "open for a long time with no rise in product temperature is not an excursion.",
            facts=(K3_DOOR,),
        ),
        Heading(2, "The excursion clock"),
        Para(
            f"{K3_CLOCK.sentence} If the reading returns inside the limit and then leaves it "
            "again, the clock starts again from zero. Readings are taken at every reading "
            "cycle, so the shift lead counts cycles and does not estimate the time by eye.",
            facts=(K3_CLOCK,),
        ),
        Heading(2, "Which sensor to use"),
        Para(
            f"{K3_SENSOR.sentence} The return-air reading and the unit display are useful context. They "
            "show what the cooling unit is doing. They do not decide whether the product went "
            "outside its limit, because air near the cooling unit changes faster than the load.",
            facts=(K3_SENSOR,),
        ),
        Heading(2, "A worked example"),
        Para(
            "A load sensor reads outside the product limit at 02:10 and inside the limit again "
            "at 02:25. The period is shorter than the definition, so it is a deviation and the "
            "excursion process does not start. If the same sensor had stayed outside the limit "
            "until 02:35, the period would be longer than the definition and the shift lead "
            "would confirm an excursion."
        ),
        Heading(2, "Loads with two limits"),
        Para(
            "Some bookings carry one limit for the whole load and some carry a limit for each "
            "pallet group. When a load has more than one limit, the clock is kept for each "
            "limit and the excursion is confirmed as soon as any one clock passes the "
            "definition."
        ),
        PageBreak(),
        Heading(1, "Actions after an excursion"),
        Bullets(
            (
                "The shift lead confirms the excursion from the record and tells the quality team.",
                "The shift lead keeps the load where it is, with the reefer unit running, "
                "unless the quality team says otherwise.",
                "The support agent logs every customer call about the load against the "
                "excursion record.",
                "The account team contacts the customer.",
                "The quality team reviews the record and decides what happens to the product.",
            )
        ),
        Heading(1, "Customer notification"),
        Para(
            f"{K3_NOTIFY.sentence} The account team holds those terms. A support agent who "
            "is asked about notification gives the customer the facts that are known, says that "
            "the account team will contact them and records the call. No one outside the "
            "account team states a notification time from memory.",
            facts=(K3_NOTIFY,),
        ),
        Heading(1, "Decision on the product"),
        Para(
            f"{K3_DECISION.sentence} The decision uses the whole temperature record, the type of "
            "product and any instruction from the shipper. Depot staff and support agents do not "
            "tell a customer that product is safe or spoiled before that decision is made.",
            facts=(K3_DECISION,),
        ),
        Heading(1, "Records"),
        Para(
            f"{K3_RECORD.sentence} The record lists the trailer or cold room, the sensors used, "
            "the time the clock started, the time it stopped, the actions taken and the people "
            "who were told. The quality team closes the record after its decision.",
            facts=(K3_RECORD,),
        ),
        Para(
            "Records are kept with the load documents. A record that is incomplete is returned "
            "to the shift lead by the quality team, who writes the reason for the return on the "
            "record. Corrections are made by adding a dated note and never by deleting text."
        ),
        Heading(1, "Review of this procedure"),
        Para(
            "The quality team reviews this procedure once a year and after any excursion that "
            "staff found hard to classify. Questions and suggested changes go to the owner named "
            "in the control block."
        ),
    ),
)

# ------------------------------------------------------------------ KB-004 (PDF, public, 2 pages)
K4_DEFINITION = Fact(
    "F-KB004-01",
    "A temperature excursion is any period in which product temperature stays outside its limit "
    "for more than 30 minutes without a break.",
)
K4_DOOR = Fact(
    "F-KB004-02",
    "Every door-open alarm is passed to the quality team, which decides whether the alarm is "
    "treated as an excursion.",
)
K4_CLOCK = Fact(
    "F-KB004-03",
    "The excursion clock starts when the return-air sensor first reads outside the product limit.",
)
K4_NOTIFY = Fact(
    "F-KB004-04",
    "The shift lead tells the customer about a confirmed excursion in line with the customer's "
    "own agreed terms.",
)

KB004 = DocSpec(
    doc_id="KB-004",
    title="Temperature Excursion Procedure v2 (2023)",
    fmt="pdf",
    acl=("public",),
    family="temperature-excursion",
    version="2.0",
    status="superseded",
    effective_from="2023-03-01",
    owner="Cold Chain Quality",
    superseded_by=("KB-003",),
    traps=("T1-declared-supersession", "T7-numeric"),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This procedure tells depot staff and the quality team when a change in product "
            "temperature becomes a temperature excursion and what must be recorded. It applies "
            "to every refrigerated and frozen load carried in a Kestrel reefer trailer or stored "
            "in a Kestrel cold room."
        ),
        Para(
            "Support agents do not confirm excursions. They pass facts to the depot shift lead "
            "and log customer calls against the excursion record."
        ),
        Heading(1, "Roles"),
        Bullets(
            (
                "The depot shift lead confirms an excursion from the telemetry record and opens "
                "the excursion record.",
                "The quality team reviews every confirmed excursion and decides what happens to "
                "the product.",
                "The account team holds the agreed terms of each customer.",
            )
        ),
        Heading(1, "Terms used"),
        Para(
            "Product limit means the temperature band printed on the booking record for the "
            "load. Return-air sensor means the probe in the airflow returning to the cooling "
            "unit. Confirmed means that the shift lead has read the record and agrees that the "
            "definition below is met."
        ),
        Heading(1, "What counts as an excursion"),
        Heading(2, "Definition"),
        Para(
            f"{K4_DEFINITION.sentence} A short reading outside the limit that returns inside the "
            "limit is a deviation. Deviations are logged by telemetry and reviewed in the weekly "
            "quality report.",
            facts=(K4_DEFINITION,),
        ),
        Heading(2, "The excursion clock"),
        Para(
            f"{K4_CLOCK.sentence} The clock stops when the reading is inside the limit again. "
            "If the reading leaves the limit a second time, the clock starts again from zero.",
            facts=(K4_CLOCK,),
        ),
        Para(
            "The return-air reading is used because it is available on every trailer. Some older "
            "trailers have no load sensors. Shift leads should treat the return-air reading as an "
            "approximation of product temperature and should say so in the record."
        ),
        PageBreak(),
        Heading(1, "Door alarms"),
        Para(
            f"{K4_DOOR.sentence} The quality team looks at the temperature record and at the "
            "length of the door-open state. Depot staff do not decide this themselves.",
            facts=(K4_DOOR,),
        ),
        Heading(1, "Actions after an excursion"),
        Bullets(
            (
                "The shift lead confirms the excursion from the record and tells the quality team.",
                "The shift lead keeps the load where it is, with the reefer unit running.",
                "The support agent logs every customer call about the load against the "
                "excursion record.",
                "The quality team reviews the record and decides what happens to the product.",
            )
        ),
        Para(
            "Depot staff must not move product to another cold room, discard it or release it "
            "until the quality team has given its decision in writing. If the load has to be "
            "moved for safety reasons, the shift lead writes down why and tells the quality team "
            "before the move."
        ),
        Heading(1, "Customer notification"),
        Para(
            f"{K4_NOTIFY.sentence} The shift lead writes the time of the call in the excursion "
            "record. If the customer cannot be reached, the shift lead asks the account team to "
            "try again and records each attempt.",
            facts=(K4_NOTIFY,),
        ),
        Heading(1, "A worked example"),
        Para(
            "A return-air sensor reads outside the product limit at 02:10 and inside the limit "
            "again at 02:25. The period is shorter than the definition, so it is a deviation. "
            "If the same sensor had stayed outside the limit until 02:45, the period would be "
            "longer than the definition and the shift lead would confirm an excursion and "
            "open the record."
        ),
        Heading(1, "Cold rooms"),
        Para(
            "Excursions in cold rooms follow the same definition. The shift lead uses the cold "
            "room sensor in place of the return-air sensor and the band for the room in place of "
            "the product limit, unless the stock in the room carries its own limit on the "
            "booking record."
        ),
        Heading(1, "Records"),
        Para(
            "The shift lead files the excursion record before the end of the shift. The record "
            "lists the trailer or cold room, the time the clock started, the time it stopped, "
            "the actions taken and the people who were told. The quality team closes the record "
            "after its decision."
        ),
        Para(
            "Records are kept with the load documents. A record that is incomplete is returned "
            "to the shift lead by the quality team. Corrections are made by adding a dated note "
            "and never by deleting text."
        ),
        Heading(1, "Review of this procedure"),
        Para(
            "The quality team reviews this procedure once a year. Questions and suggested "
            "changes go to the owner named in the control block."
        ),
    ),
)

# ------------------------------------------------------------------ KB-012 (PDF, public, 2 pages)
K12_LIMIT = Fact(
    "F-KB012-01",
    "For pharma loads an excursion starts after 10 minutes outside the product limit, which is "
    "stricter than the general rule in KB-003.",
)
K12_BAND = Fact(
    "F-KB012-02",
    "Pharma loads are booked with a limit band that is printed on the booking record and on "
    "the trailer label.",
)
K12_LOGGER = Fact(
    "F-KB012-03",
    "A pharma load carries a data logger that stays sealed until the consignee opens it.",
)
K12_MOVE = Fact(
    "F-KB012-04",
    "The quality team must be called before any pharma load is moved off its trailer after an "
    "excursion.",
)
K12_WHY = Fact(
    "F-KB012-05",
    "The limit is shorter because the shipper's quality agreement allows pharma product only a "
    "brief time outside its band.",
)

KB012 = DocSpec(
    doc_id="KB-012",
    title="Pharma Load Handling",
    fmt="pdf",
    acl=("public",),
    family="pharma-handling",
    version="1.1",
    status="current",
    effective_from="2025-03-15",
    owner="Cold Chain Quality",
    review_due="2026-03-15",
    traps=("L1-lookalike",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This guide covers loads of pharmaceutical product carried in a Kestrel reefer "
            "trailer or stored in a Kestrel cold room. It adds to the general excursion "
            "procedure and does not replace it. Where this guide is silent, staff follow the "
            "general procedure."
        ),
        Heading(1, "Who this guide is for"),
        Para(
            "Depot shift leads, dock staff and drivers use this guide when a pharma load is "
            "booked. The quality team uses it as the reference when it reviews a pharma "
            "excursion record."
        ),
        Heading(1, "Booking and labelling"),
        Para(
            f"{K12_BAND.sentence} Staff check the band against the label before loading and "
            "tell the shift lead if the two differ. A load whose band cannot be read is not "
            "loaded.",
            facts=(K12_BAND,),
        ),
        Para(
            f"{K12_LOGGER.sentence} Depot staff must not open the logger, move it to another "
            "load or reset it. A broken seal is recorded in the excursion record at once.",
            facts=(K12_LOGGER,),
        ),
        Heading(1, "Excursion limit for pharma loads"),
        Para(
            f"{K12_LIMIT.sentence} A temperature excursion is any period in which product "
            "temperature stays outside its limit for longer than the pharma limit without a "
            "break. The clock starts when a load sensor first reads outside the product limit "
            "and stops when it reads inside the limit again.",
            facts=(K12_LIMIT,),
        ),
        Para(
            f"{K12_WHY.sentence} The difference is deliberate. The two limits do not disagree: "
            "the general limit applies to ordinary loads and the pharma limit applies only to "
            "loads booked as pharma.",
            facts=(K12_WHY,),
        ),
        Para(
            "As in the general procedure, a door-open alarm on its own is not an excursion. The "
            "shift lead looks at the product temperature record and applies the pharma limit to "
            "the record."
        ),
        PageBreak(),
        Heading(1, "Reading the limit"),
        Para(
            "The shift lead reads the product limit from the booking record every time. Pharma "
            "bands are narrower than the bands used for food, and two pharma customers can have "
            "different bands, so the limit is never taken from memory or from a similar load."
        ),
        Heading(1, "Dock and yard rules"),
        Bullets(
            (
                "Pharma trailers are loaded last and unloaded first at the dock.",
                "A pharma trailer waiting in the yard stays connected to shore power.",
                "Dock staff do not stack other freight against a pharma pallet.",
                "The driver checks that the logger seal is whole when the load is handed over "
                "and signs the handover sheet.",
            )
        ),
        Heading(1, "After an excursion"),
        Bullets(
            (
                "The shift lead confirms the excursion from the record and tells the quality "
                "team at once.",
                "The shift lead keeps the load where it is, with the reefer unit running.",
                f"{K12_MOVE.sentence} The quality team may ask for the load to be held on the "
                "trailer so that the logger can be read by the consignee.",
                "The account team contacts the customer and the consignee.",
            ),
            facts=(K12_MOVE,),
        ),
        Heading(1, "Customer contact"),
        Para(
            "Pharma customers have their own agreed terms and their own contacts. Support agents "
            "pass every call about a pharma load to the account team and do not discuss product "
            "safety. The account team holds the notification terms for each customer."
        ),
        Heading(1, "Training and audit"),
        Para(
            "Shift leads who handle pharma loads complete a short course given by the quality "
            "team before they take a pharma booking for the first time. The quality team audits "
            "a sample of pharma excursion records each quarter and reports what it finds to the "
            "depot operations managers."
        ),
        Para(
            "Worked example. A load sensor reads outside the product limit at 03:00 and inside "
            "the limit again at 03:07. That is a deviation under both the general rule and "
            "this guide. If the sensor had stayed outside the limit until 03:12, the period would "
            "be longer than the pharma limit, so the shift lead would confirm an excursion for "
            "the pharma load. The general rule in KB-003 would not yet have been met."
        ),
        Heading(1, "Records"),
        Para(
            "The excursion record for a pharma load lists the logger serial number, the seal "
            "state, the sensors used, the time the clock started, the time it stopped and the "
            "people who were told. The quality team keeps a copy of the logger report with the "
            "record."
        ),
        Heading(1, "What this guide does not cover"),
        Para(
            "Air freight and customs brokerage are not part of Kestrel's service. Questions about "
            "pharma loads that travel by air before or after the road leg go to the shipper."
        ),
    ),
)

DOCS = [KB003, KB004, KB012]
