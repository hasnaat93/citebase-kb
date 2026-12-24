"""KB-001 and KB-002: the two alarm documents of conflict A (door-open alarm, 10 min vs 7 min).

Both are current, owned by different teams and never mention each other. The threshold
sentences are worded alike on purpose so that the conflict detector can find the pair.
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, PageBreak, Para

# ------------------------------------------------------------------ KB-001 (Markdown, support)
K1_THRESHOLD = Fact(
    "F-KB001-01",
    "The door-open alarm fires after 10 minutes of continuous door-open state on a reefer trailer.",
)
K1_STATE = Fact(
    "F-KB001-02",
    "A door-open state is cleared only when the door sensor reports closed for a full reading cycle.",
)
K1_UNIT = Fact(
    "F-KB001-03",
    "Ask whether the reefer unit is running before you open a ticket.",
)
K1_TICKET = Fact(
    "F-KB001-04",
    "Open the ticket in the Alarm Desk queue with the category Door State.",
)
K1_NOTIFY = Fact(
    "F-KB001-05",
    "This runbook does not set a customer notification time; notification follows the terms "
    "agreed with each customer.",
)
K1_TREND = Fact(
    "F-KB001-06",
    "A door-open alarm says that a door may have been left open and does not say that the load "
    "has warmed up.",
)

KB001 = DocSpec(
    doc_id="KB-001",
    title="Reefer Door-Open Alarm Response (Support Runbook)",
    fmt="md",
    acl=("support",),
    family="door-open-alarm",
    version="1.4",
    status="current",
    effective_from="2025-04-01",
    owner="Support Operations",
    review_due="2026-04-01",
    traps=("T3-conflict-A",),
    blocks=(
        Heading(1, "Purpose and scope"),
        Para(
            "This runbook is for support agents who take calls about reefer trailers that show a "
            "door-open alarm. It explains what the alarm means, what to check on the first call "
            "and how to pass the case to a depot. It does not cover temperature alarms, power "
            "alarms or sensor faults, which have their own pages in the document library."
        ),
        Para(
            "Support agents work from the alarm list in Kestrel Fleet Telemetry. Depot staff act on "
            "the same alarm at the trailer. This page describes the support side only: what to "
            "ask, what to record and what to say to the customer."
        ),
        Heading(1, "What the alarm means"),
        Heading(2, "Door state and alarm state"),
        Para(
            "Every Kestrel reefer trailer has a door sensor on each rear door. Some trailers also "
            "have one on the side door. Kestrel Fleet Telemetry reports the door state once per "
            f"reading cycle. {K1_STATE.sentence} The state is what the sensor sees. The alarm is "
            "raised by the telemetry rules when the state has lasted long enough to matter.",
            facts=(K1_STATE,),
        ),
        Heading(2, "Alarm threshold"),
        Para(
            f"{K1_THRESHOLD.sentence} The timer starts at the first reading that shows an open "
            "door and starts again if the state clears. The alarm appears in the alarm list with "
            "the trailer number, the depot and the time the state began.",
            facts=(K1_THRESHOLD,),
        ),
        Heading(3, "Normal door activity"),
        Para(
            "A short door-open state during loading or unloading is normal. Dock staff open the "
            "doors many times a day. The alarm is meant to catch doors that were left open, not "
            "doors that are in use."
        ),
        Heading(2, "What the alarm does not tell you"),
        Para(
            f"{K1_TREND.sentence} Product temperature is read from the return-air sensor and the "
            "load sensors, which is a separate question. Look at the temperature trend before you "
            "tell a customer anything about the product, and never guess.",
            facts=(K1_TREND,),
        ),
        Para(
            "The alarm also does not say who left the door open. Drivers and dock staff both "
            "work at the same trailer, so leave blame out of the ticket and write down only what "
            "you were told."
        ),
        Heading(1, "First call checks"),
        Para("Work through these checks in order. Most calls need only the first four."),
        Bullets(
            (
                "Confirm the trailer number and the depot from the alarm list.",
                "Ask the driver, or the dock lead if the trailer is parked, whether the doors are "
                "open or closed right now.",
                f"{K1_UNIT.sentence} A running unit with open doors loses cold air quickly. A "
                "stopped unit loses it more slowly but cannot recover.",
                "Look at the return-air temperature trend for the last hour in Kestrel Fleet "
                "Telemetry and note whether it is flat, rising or falling.",
                "Check the booking record for a planned stop that explains an open door, such as "
                "a live unload or a customer inspection.",
                "Check whether the trailer already has an open ticket for the same alarm.",
            ),
            facts=(K1_UNIT,),
        ),
        Heading(2, "Cases that go to the depot at once"),
        Bullets(
            (
                "The trailer is parked at a depot with its doors open and nobody is near it.",
                "The driver cannot be reached and the temperature trend is rising.",
                "The same trailer has raised the alarm twice in one shift.",
                "The customer reports that the load is visibly affected.",
            )
        ),
        Heading(1, "Opening the ticket"),
        Para(
            f"{K1_TICKET.sentence} Add the trailer number, the depot, the time the alarm was raised "
            "and what the driver or dock lead told you. Do not paste temperature readings into "
            "the ticket unless you are asked to. The telemetry record holds them and the ticket "
            "only needs to point to it.",
            facts=(K1_TICKET,),
        ),
        Para(
            "A ticket stays open while the door-open state continues. Close it only after the "
            "door sensor has reported closed and the depot has noted who closed the door."
        ),
        Heading(1, "Talking to the customer"),
        Heading(2, "Notification"),
        Para(
            "Customers often ask whether they must be told about an alarm. "
            f"{K1_NOTIFY.sentence} Those terms are kept by the account team. If you do not know "
            "the terms for a customer, say so and pass the question to the account team instead "
            "of giving a time from memory.",
            facts=(K1_NOTIFY,),
        ),
        Heading(2, "What to say"),
        Para(
            "Give the facts you have: the trailer number, the time the alarm was raised, what the "
            "door sensor shows now and what the driver says. Say what you do not know. Do not "
            "promise that the load is safe and do not say that it is spoiled. Both statements "
            "belong to the quality team after it has seen the temperature record."
        ),
        Para(
            "If the customer asks for the temperature record, say that the account team will send "
            "it. Support agents do not send telemetry exports."
        ),
        Heading(1, "Handover and records"),
        Para(
            "Every door-open alarm that reaches a ticket needs three things in the record: the "
            "state of the door when you first looked, the action you asked for and the name of "
            "the depot contact who accepted the case. A handover without a named contact is not "
            "finished."
        ),
        Bullets(
            (
                "Write times as they appear in the alarm list, in the depot's local time.",
                "Link the ticket to the trailer, not to the load, so that the next shift can find "
                "it from the alarm list.",
                "If the depot disagrees with what the alarm list shows, record both views and "
                "leave the alarm list as it is.",
            )
        ),
        Heading(1, "Two examples"),
        Para(
            "A driver calls from a customer's yard. The alarm list shows a door-open alarm on "
            "the trailer. The driver says the doors are shut, and the door sensor still reports "
            "open. Ask the driver to look at the magnet on the door frame. If the doors are "
            "shut and the sensor is wrong, open the ticket with the category Sensor Fault, say "
            "in the ticket that the alarm is probably false and leave the repair to the "
            "telemetry engineers."
        ),
        Para(
            "A dock lead at a depot calls to say that a trailer was left with its doors open over "
            "a break and has now been closed. Ask whether the unit was running, write the answer "
            "in the ticket and note the time the doors were closed. Tell the dock lead that the "
            "ticket will be closed once the door sensor reports closed."
        ),
        Heading(1, "Out of scope"),
        Para(
            "This page does not cover alarms from cold rooms inside depots. Those are handled by "
            "depot staff. Support agents who receive a call about a cold room should take the "
            "depot name and the room and pass the call to the depot at once."
        ),
    ),
)

# ------------------------------------------------------------------ KB-002 (PDF, public, 3 pages)
K2_THRESHOLD = Fact(
    "F-KB002-01",
    "The door-open alarm fires after 7 minutes of continuous door-open state on a reefer trailer.",
)
K2_NORD = Fact(
    "F-KB002-02",
    "At Depot Nord the shift lead acknowledges a cold room alarm within 5 minutes.",
)
K2_OPEN_ITEM = Fact(
    "F-KB002-03",
    "Dock staff treat a door-open state on a parked reefer trailer as an open item until the "
    "door sensor reports closed.",
)
K2_LOG = Fact(
    "F-KB002-04",
    "The shift lead records every cold room alarm in the shift log before the end of the shift.",
)
K2_CLOSE = Fact(
    "F-KB002-05",
    "Dock staff close a trailer door that has been left open and write the time in the shift log.",
)
K2_BAND = Fact(
    "F-KB002-06",
    "Cold room temperature bands are set by the depot facilities team and are posted on the "
    "cold room door.",
)

KB002 = DocSpec(
    doc_id="KB-002",
    title="Depot Cold Room Alarm Handling (Ops Guide)",
    fmt="pdf",
    acl=("public",),
    family="cold-room-alarm",
    version="2.1",
    status="current",
    effective_from="2025-02-10",
    owner="Depot Operations",
    review_due="2026-02-10",
    traps=("T3-conflict-A", "T9-hyphen-wrap"),
    blocks=(
        Heading(1, "Scope"),
        Para(
            "This guide is for depot shift leads, dock staff and the depot operations manager. It "
            "describes how a depot handles an alarm raised for a cold room or for a reefer trailer "
            "on its dock. It applies to every Kestrel depot unless a depot adds a local note. It "
            "does not describe temperature excursion decisions, which are made under the "
            "excursion procedure."
        ),
        Para(
            "Every depot has at least one cold room for chilled and frozen stock and a row of "
            "dock doors where reefer trailers are loaded and unloaded. Alarms from both come "
            "into one board that the shift lead watches during the whole shift."
        ),
        Heading(1, "Roles"),
        Bullets(
            (
                "The shift lead owns the board for the whole shift and acknowledges alarms.",
                "The dock lead tells the shift lead which doors and trailers are in use.",
                "Dock staff act on alarms at the trailer or the cold room door.",
                "The depot operations manager reviews the shift log and the board history.",
            )
        ),
        Heading(1, "Alarm types"),
        Heading(2, "Cold room alarms"),
        Para(
            "A cold room alarm is raised when a cold room sensor reports a temperature outside "
            "the band set for that room, or when a cold room door sensor reports open for longer "
            f"than the room limit. {K2_BAND.sentence} Staff must not change a band without a "
            "written request from the facilities team.",
            facts=(K2_BAND,),
        ),
        Heading(2, "Reefer trailer alarms"),
        Para(
            "A reefer trailer alarm comes from Kestrel Fleet Telemetry and is raised for a "
            "trailer on the dock or in the yard. The two alarms seen most often are the "
            "return-air alarm and the alarm for an open door. Both appear on the same board as the cold "
            "room alarms and carry the trailer number."
        ),
        PageBreak(),
        Heading(1, "Alarm thresholds"),
        Heading(2, "Door-open alarm"),
        Para(
            f"{K2_THRESHOLD.sentence} The timer starts at the first reading that shows an open "
            "door and starts again if the state clears. The alarm shows on the board with the "
            "trailer number, the dock door and the time the state began.",
            facts=(K2_THRESHOLD,),
        ),
        Para(
            "Loading and unloading open doors for long stretches. A trailer that is being worked "
            "is expected to show an open state, and the dock lead tells the shift lead which "
            "doors are in use. Dock staff also know that a trailer left unattended with its doors "
            f"apart will raise the alarm. {K2_OPEN_ITEM.sentence} The board shows the open item "
            "in a separate line on the dock view.",
            facts=(K2_OPEN_ITEM,),
        ),
        Heading(2, "Acknowledgement"),
        Para(
            "Every alarm on the board must be acknowledged by a person, not by the system. "
            "Acknowledging an alarm means the shift lead has seen it, has named who will act and "
            f"has written that name on the board. {K2_NORD.sentence} Other depots set their own "
            "acknowledgement time in their local note.",
            facts=(K2_NORD,),
        ),
        Para(
            "An alarm that is not acknowledged in time is raised to the depot operations manager "
            "by the board. The manager does not act on the alarm. The manager asks the shift lead "
            "why it was not acknowledged and records the answer."
        ),
        Heading(2, "Local notes"),
        Para(
            "Each depot keeps a local note with its cold room bands, its dock door numbers and "
            "the names of the roles on the board. A local note may add steps and may set the "
            "acknowledgement time for the depot. It may not change the alarm limits in this "
            "guide. A depot that thinks a limit is wrong asks the owner of this guide to review "
            "it."
        ),
        Heading(2, "Return-air alarm"),
        Para(
            "The return-air alarm is raised when the return-air temperature of a trailer stays "
            "outside its band. It is a warning about the cooling unit and the load. It is not a "
            "decision that product is damaged. That decision is taken later, with the full "
            "temperature record, by the quality team."
        ),
        PageBreak(),
        Heading(1, "Actions on the dock"),
        Heading(2, "Door left open"),
        Para(
            f"{K2_CLOSE.sentence} If the trailer is loaded, the dock lead also checks that the "
            "reefer unit is running and tells the shift lead what the unit display shows. If the "
            "unit is stopped, the shift lead asks the fleet desk whether it can be restarted "
            "from the cab or must be restarted at the unit.",
            facts=(K2_CLOSE,),
        ),
        Heading(2, "Cold room doors"),
        Bullets(
            (
                "Close the door and check that the latch is seated.",
                "Check the room temperature on the display and compare it with the band on the "
                "door.",
                "Move chilled stock away from the doorway if the display is above the band.",
                "Tell the shift lead which racks were near the door.",
            )
        ),
        Heading(1, "Records"),
        Para(
            f"{K2_LOG.sentence} The entry names the alarm, the room or trailer, the person who "
            "acknowledged it, the action taken and the time the alarm cleared. Entries are short "
            "and plain. An entry that says only 'door fixed' will be sent back for more detail.",
            facts=(K2_LOG,),
        ),
        Para(
            "The depot operations manager reads the shift log each week and picks three entries "
            "at random to check against the board history. Gaps between the board and the log "
            "are discussed at the weekly depot meeting."
        ),
        Heading(1, "Common causes"),
        Bullets(
            (
                "A door was propped open for cleaning and then forgotten.",
                "A trailer was parked at a door that is not on the dock lead's list.",
                "A door sensor magnet has worked loose and reports open when the door is shut.",
                "A cold room door latch is worn and does not seat.",
            )
        ),
        Para(
            "New shift leads are shown the board and the shift log in their first week. They "
            "work a full shift beside an experienced shift lead before they run the board alone."
        ),
        Heading(1, "Handover"),
        Para(
            "At the end of a shift the outgoing shift lead lists every alarm that is still open "
            "and tells the incoming shift lead what was done and what is left. The incoming lead "
            "acknowledges the list on the board. An alarm may not pass between shifts without "
            "this step."
        ),
    ),
)

DOCS = [KB001, KB002]
