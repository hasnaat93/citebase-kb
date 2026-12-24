"""KB-005, KB-006 and KB-007: dock scheduling, pre-trip inspection and backhaul matching.

KB-005 keeps one ordinary section ("Late arrivals") with no numbers so that a held-out paragraph
can be appended later. KB-006 holds the 45 minute pre-cool figure that KB-011 echoes with a
different unit (look-alike L2). No number is stated here about the dock late-arrival grace window.
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, PageBreak, Para

# ------------------------------------------------------------------ KB-005 (DOCX, public)
K5_BOOK = Fact(
    "F-KB005-01",
    "Dock appointments are booked in the Dock Scheduler and each appointment is for one trailer "
    "at one dock door.",
)
K5_EARLY = Fact(
    "F-KB005-02",
    "Reefer trailers are offered the earliest slots of the day so that cold loads wait less "
    "time at the dock.",
)
K5_CHANGE = Fact(
    "F-KB005-03",
    "A carrier changes an appointment in the Dock Scheduler and does not change it by telephone.",
)
K5_LATE = Fact(
    "F-KB005-04",
    "The dock coordinator decides whether a late trailer keeps its slot or is moved to the next "
    "free one.",
)
K5_ROLE = Fact(
    "F-KB005-05",
    "A booking made through the Booking API creates an appointment request that the dock "
    "coordinator must confirm.",
)
K5_DWELL = Fact(
    "F-KB005-06",
    "Dwell time is the period from the moment a trailer is checked in at the gate to the moment "
    "it is checked out.",
)

KB005 = DocSpec(
    doc_id="KB-005",
    title="Dock Appointment Scheduling Guide",
    fmt="docx",
    acl=("public",),
    family="dock-scheduling",
    version="1.2",
    status="current",
    effective_from="2025-01-15",
    owner="Dock Operations",
    review_due="2026-01-15",
    traps=("heldout-slot-late-arrival",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This guide explains how carriers, drivers and depot staff book and change a dock "
            "appointment at a Kestrel depot. It is written for the dock coordinators who run the "
            "schedule and for the carriers who use it. It covers booking, changes, late arrivals "
            "and the records that depots keep."
        ),
        Para(
            "A dock appointment gives a trailer the right to a dock door at a stated time. It "
            "keeps the yard orderly, keeps the doors busy and keeps cold loads from waiting in "
            "the yard longer than they need to."
        ),
        Heading(1, "Roles"),
        Bullets(
            (
                "The dock coordinator owns the schedule for the depot and confirms bookings.",
                "The gate officer checks trailers in and out and reports the check-in time.",
                "The dock lead runs the doors and tells the coordinator when a door is blocked.",
                "The carrier or the driver books, changes and cancels appointments.",
            )
        ),
        Heading(1, "How appointments work"),
        Heading(2, "Booking"),
        Para(
            f"{K5_BOOK.sentence} The scheduler shows the free slots for each door and the type of "
            "load each door can take. Doors with cold room access are marked, and only reefer "
            "trailers and cold stock are offered those doors.",
            facts=(K5_BOOK,),
        ),
        Para(
            f"{K5_ROLE.sentence} The coordinator checks the load type, the trailer type and the "
            "door before confirming. The carrier receives the confirmation in the scheduler and "
            "does not need to ask for it again.",
            facts=(K5_ROLE,),
        ),
        Heading(2, "Slot order"),
        Para(
            f"{K5_EARLY.sentence} Ambient loads are placed after the reefer slots. Backhaul "
            "pickups use the quiet slots between the main waves.",
            facts=(K5_EARLY,),
        ),
        Heading(2, "Changes and cancellations"),
        Para(
            f"{K5_CHANGE.sentence} The change is recorded with the name of the person who made "
            "it. A telephone change cannot be recorded in the same way, so the coordinator "
            "will ask the carrier to repeat it in the scheduler before acting on it.",
            facts=(K5_CHANGE,),
        ),
        Para(
            "A carrier that no longer needs a slot cancels it as early as it can. A released slot "
            "can be offered to another trailer, and a slot that is held without a trailer "
            "costs the whole yard time."
        ),
        Heading(1, "At the gate"),
        Para(
            f"{K5_DWELL.sentence} Dwell time is measured by the gate system and is reported to "
            "the depot operations manager each week. A long dwell time is a reason to look at "
            "the schedule and is not a measure of a driver's work.",
            facts=(K5_DWELL,),
        ),
        Bullets(
            (
                "The driver shows the appointment reference at the gate.",
                "The gate officer checks the trailer number against the appointment.",
                "The officer tells the driver which door to use and where to wait.",
                "The driver tells the dock lead if the trailer is a reefer and the unit is "
                "running.",
            )
        ),
        Heading(1, "Late arrivals"),
        Para(
            f"Trailers do arrive after their slot. {K5_LATE.sentence} The coordinator looks at "
            "the doors that are free, the type of load and the other trailers that are waiting. "
            "Cold loads are given priority over ambient loads when both are waiting for the "
            "same door.",
            facts=(K5_LATE,),
        ),
        Para(
            "The coordinator tells the driver at the gate what has been decided and writes the "
            "decision in the scheduler. A driver who disagrees with the decision may ask the "
            "dock lead to review it, and the coordinator records the review."
        ),
        Heading(1, "Door types"),
        Para(
            "Most depots have three kinds of door. Cold doors open into a cold room through a "
            "sealed dock shelter. Chilled doors serve trailers that stay on the dock while they "
            "are loaded from the floor. Ambient doors serve everything else. The scheduler "
            "shows the kind of each door and does not offer a cold door to an ambient trailer "
            "unless no other door is free."
        ),
        Heading(1, "Reading the scheduler"),
        Para(
            "The scheduler shows a grid of doors and slots. A solid block is a confirmed "
            "appointment. An outlined block is a request that has not been confirmed. A grey "
            "block is a door that is closed for repair or cleaning. Coordinators fix a grey "
            "block by writing the reason, so that carriers can see why a door is not offered."
        ),
        Heading(1, "Common problems"),
        Bullets(
            (
                "A carrier books the same trailer twice. The coordinator asks the carrier which "
                "booking to keep and cancels the other.",
                "A trailer arrives at the wrong depot. The gate officer tells the coordinator, "
                "who finds out where the appointment was made.",
                "A door is blocked by a trailer that has finished. The dock lead asks the "
                "driver to pull away and the coordinator notes the delay.",
            )
        ),
        Heading(1, "Dock priorities"),
        Bullets(
            (
                "Reefer trailers with a confirmed appointment come first.",
                "Pharma loads come before other reefer loads at the same door.",
                "Ambient loads with a confirmed appointment come next.",
                "Trailers without an appointment wait until a door is free and no booked trailer "
                "is waiting.",
            )
        ),
        Heading(1, "Records"),
        Para(
            "The scheduler keeps the appointment, every change, the gate check-in and check-out "
            "and the coordinator's decisions. The depot operations manager uses these records "
            "to review how the dock is used. Records are not edited after the day they were "
            "made. A mistake is corrected by a new entry that refers to the old one."
        ),
        Heading(1, "What this guide does not cover"),
        Para(
            "Kestrel does not carry air freight and does not offer customs brokerage. Requests "
            "for either are declined at booking and do not receive an appointment. The guide "
            "also does not cover yard moves between depots, which are planned by the network "
            "planners."
        ),
    ),
)

# ------------------------------------------------------------------ KB-006 (PDF, public, 2 pages)
K6_PRECOOL = Fact(
    "F-KB006-01",
    "Pre-cool the trailer for 45 minutes before loading.",
)
K6_DOOR = Fact(
    "F-KB006-02",
    "The driver must not leave the yard while a door sensor reports open.",
)
K6_TEST = Fact(
    "F-KB006-03",
    "Run the reefer unit self-test and write down any fault code that it shows.",
)
K6_SEAL = Fact(
    "F-KB006-04",
    "Check that every door seal is whole and that the door closes without force.",
)
K6_LOG = Fact(
    "F-KB006-05",
    "The driver records the inspection in the driver app before the trailer is released for "
    "loading.",
)

KB006 = DocSpec(
    doc_id="KB-006",
    title="Pre-trip Reefer Inspection",
    fmt="pdf",
    acl=("public",),
    family="pre-trip-inspection",
    version="2.0",
    status="current",
    effective_from="2024-09-01",
    owner="Fleet Maintenance",
    review_due="2026-09-01",
    traps=("L2-lookalike",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This page lists the checks a driver makes on a reefer trailer before it is loaded "
            "and before it leaves the yard. The checks take a few minutes and prevent most of "
            "the faults that otherwise appear on the road. They apply to every Kestrel reefer "
            "trailer, including trailers that are on loan from another depot."
        ),
        Heading(1, "Before the trailer is loaded"),
        Heading(2, "Walk-round"),
        Bullets(
            (
                K6_SEAL.sentence,
                "Look at the floor of the load space and remove debris and standing water.",
                "Look at the air chute at the front of the load space. It must be whole and "
                "hang straight.",
                "Look under the trailer for fluid leaks and report any you find to the fleet desk.",
            ),
            facts=(K6_SEAL,),
        ),
        Heading(2, "Reefer unit"),
        Para(
            f"{K6_TEST.sentence} A fault code that is shown but not written down cannot be "
            "traced later. If the unit will not start, tell the fleet desk and do not load the "
            "trailer.",
            facts=(K6_TEST,),
        ),
        Para(
            "Check the fuel level for the unit and, on electric units, that the shore power cable "
            "is connected and undamaged. Check that the unit set point matches the set point on "
            "the booking record for the load."
        ),
        Heading(2, "Pre-cool"),
        Para(
            f"{K6_PRECOOL.sentence} Pre-cooling brings the load space and the walls down to the "
            "set point so that warm walls do not heat the load. Start the pre-cool with the doors "
            "closed. Loading into a trailer that has not been pre-cooled is a reason to tell the "
            "shift lead.",
            facts=(K6_PRECOOL,),
        ),
        Para(
            "Record anything that looks wrong, even if it does not stop the trip. A small fault "
            "that is written down gets fixed on the next visit. A small fault that is not "
            "written down tends to become a breakdown on the road."
        ),
        PageBreak(),
        Heading(1, "Sensors and doors"),
        Para(
            "The trailer carries load sensors, a return-air sensor and a door sensor on each rear "
            "door. Telemetry shows all of them in Kestrel Fleet Telemetry. The driver checks the "
            "readings with the dock lead before loading starts."
        ),
        Bullets(
            (
                "Each load sensor shows a reading that is close to the load space temperature.",
                "The return-air sensor shows a reading that follows the unit.",
                "Each door sensor reports closed when the door is closed and open when it is "
                "opened.",
                f"{K6_DOOR.sentence} Doors are closed and the sensors read closed before the "
                "trailer moves.",
            ),
            facts=(K6_DOOR,),
        ),
        Heading(1, "Records"),
        Para(
            f"{K6_LOG.sentence} The entry lists the checks made, the fault codes seen and the "
            "name of the driver. A trailer without an entry for the day is not released.",
            facts=(K6_LOG,),
        ),
        Heading(1, "When a check fails"),
        Para(
            "A trailer that fails a check stays at the depot. The driver tells the fleet desk, "
            "writes the reason in the driver app and takes another trailer if one is available. "
            "Drivers must not try to fix a unit fault themselves. Fleet maintenance staff fix "
            "unit faults and record the repair."
        ),
        Heading(1, "Common faults"),
        Bullets(
            (
                "The unit starts but the set point on the display is not the one on the booking.",
                "A door seal is torn at a corner and lets warm air in along the door edge.",
                "The air chute has come loose and blocks the flow to the rear of the load.",
                "A sensor lead has been pulled out of its clip and hangs in the load space.",
                "The shore power cable has a damaged plug and gives an intermittent supply.",
            )
        ),
        Heading(1, "Cold weather"),
        Para(
            "In freezing weather, check that the door seals have not frozen to the frame and "
            "that the drain holes in the floor are clear. Ice in the drains lets water stand "
            "in the load space. A trailer that carries chilled product in winter may need the "
            "unit set to heat. The set point on the booking record is the guide, and the "
            "driver asks the shift lead if the set point looks wrong for the weather."
        ),
        Heading(1, "Handover to the next driver"),
        Para(
            "A trailer that changes drivers during a trip is inspected again by the driver who "
            "takes it over. The first driver tells the second driver about any fault codes and "
            "any open items in the driver app. The second driver adds an entry of their own."
        ),
        Heading(1, "Driver notes"),
        Para(
            "Drivers who carry pharma loads follow the extra checks in the pharma handling "
            "guide. Drivers who see a fault pattern on several trailers at one depot should "
            "tell the fleet desk, because a pattern often points to a shared cause such as a "
            "damaged shore power post."
        ),
    ),
)

# ------------------------------------------------------------------ KB-007 (DOCX, ops)
K7_DETOUR = Fact(
    "F-KB007-01",
    "A backhaul load may add at most 80 kilometres to the empty return route without approval "
    "from the network planner.",
)
K7_CLEAN = Fact(
    "F-KB007-02",
    "A reefer trailer is matched only to a backhaul load that its last cargo allows, and the "
    "planner checks the wash record first.",
)
K7_CONFIRM = Fact(
    "F-KB007-03",
    "The planner confirms a backhaul match before the outbound trailer is unloaded.",
)
K7_EMPTY = Fact(
    "F-KB007-04",
    "Empty running is the share of trailer distance driven with no load on board.",
)
K7_AIR = Fact(
    "F-KB007-05",
    "Kestrel does not carry air freight and does not offer customs brokerage, so loads that need "
    "either are declined at booking.",
)

KB007 = DocSpec(
    doc_id="KB-007",
    title="Backhaul Load Matching Guide",
    fmt="docx",
    acl=("ops",),
    family="backhaul-matching",
    version="1.1",
    status="current",
    effective_from="2025-05-01",
    owner="Network Planning",
    review_due="2026-05-01",
    traps=("T10-adjacent",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "A backhaul is a load carried on the return leg of a trip that would otherwise run "
            "empty. This guide tells network planners and depot operations managers how Kestrel "
            "finds, checks and confirms backhaul loads, and when a match needs approval."
        ),
        Para(
            f"{K7_EMPTY.sentence} It is one of the measures the operations managers watch each "
            "month. A good match lowers it. A poor match raises costs elsewhere, for example by "
            "holding a trailer at a depot that needs it the next morning.",
            facts=(K7_EMPTY,),
        ),
        Heading(1, "Roles"),
        Bullets(
            (
                "Network planners find and confirm matches.",
                "Depot operations managers approve matches that break a rule.",
                "Dock coordinators receive the trailer at the pick-up and delivery depots.",
                "The account team speaks to customers about timing and price.",
            )
        ),
        Heading(1, "How a match is found"),
        Heading(2, "Sources of loads"),
        Para(
            "Backhaul loads come from three places: customers who book directly through the "
            "Booking API, partner carriers that pass on work for a route they do not run and "
            "regular customers with a standing return flow. Each source has an entry in the "
            "planning board, and the planner sees all of them in one list."
        ),
        Heading(2, "Matching rules"),
        Bullets(
            (
                "The pick-up point must lie on or near the return route of the trailer.",
                f"{K7_DETOUR.sentence}",
                "The delivery point must be at or near the depot where the trailer is needed next.",
                "The product limit of the load must be compatible with the set point of the "
                "trailer.",
                "The trailer must be free from an earlier booking on the day of the return.",
            ),
            facts=(K7_DETOUR,),
        ),
        Heading(2, "Trailer and last cargo"),
        Para(
            f"{K7_CLEAN.sentence} A trailer that last carried strong-smelling product needs a "
            "wash before it takes dairy or bakery freight. The planner may not skip this check "
            "because the load is urgent.",
            facts=(K7_CLEAN,),
        ),
        Heading(1, "Confirming a match"),
        Para(
            f"{K7_CONFIRM.sentence} The planner writes the match in the planning board, tells the "
            "depot that holds the trailer and tells the dock coordinator at the pick-up depot. "
            "The driver receives the new trip in the driver app.",
            facts=(K7_CONFIRM,),
        ),
        Para(
            "If the outbound trailer is delayed, the planner re-checks the match. A match that "
            "can no longer be met is released and the customer is told by the account team. The "
            "planner does not make promises about timing on behalf of the account team."
        ),
        Heading(1, "A worked match"),
        Para(
            "A trailer delivers frozen goods to a depot in the north and is due back at its home "
            "depot the next morning. The planning board offers a chilled load at a depot "
            "close to the return route. The planner checks the route, sees that the pick-up lies "
            "near the way home, checks the wash record, finds that the trailer last carried "
            "frozen goods and that the new load is chilled, and checks that the set point can be "
            "changed. The match is within the rules. The planner confirms it and tells the "
            "depots."
        ),
        Heading(1, "Partner carriers"),
        Para(
            "Partner carriers sometimes offer a load that fits the return route of a Kestrel "
            "trailer. The planner treats it like any other source of loads, with one addition. "
            "The planner checks that the partner's terms allow Kestrel to carry the load "
            "and writes the partner's name in the planning board."
        ),
        Heading(1, "Why matches fail"),
        Bullets(
            (
                "The load is ready later than the trailer can wait.",
                "The pick-up depot has no free dock door at the right time.",
                "The set point of the load does not fit the next booking for the trailer.",
                "The wash record is missing or is out of date.",
                "The customer changes the load after the match was confirmed.",
            )
        ),
        Para(
            "The planner records the reason in the planning board for each match that fails. "
            "Operations managers read these reasons each month and look for patterns, such as "
            "one depot that often has no door free at the pick-up time."
        ),
        Heading(1, "Approvals"),
        Para(
            "Some matches need approval from the network planner or the depot operations "
            "manager. A match needs approval when it breaks one of the matching rules, when the "
            "load is pharma, or when the trailer would be absent from a depot with a busy "
            "morning wave."
        ),
        Bullets(
            (
                "The planner writes the reason for the exception in the planning board.",
                "The approver records the decision and the date.",
                "A declined match is released at once so that the load can go elsewhere.",
            )
        ),
        Heading(1, "Measures"),
        Para(
            "Operations managers receive a monthly report that lists backhaul loads by route, the "
            "number of matches that needed approval and the number that were released. The "
            "report is for planning. It is not used to rank planners, because the best match "
            "depends on which loads were on offer."
        ),
        Heading(1, "What this guide does not cover"),
        Para(
            f"{K7_AIR.sentence} The guide also does not cover loads for other carriers that use "
            "Kestrel depots as a transfer point. Those are handled in the partner terms.",
            facts=(K7_AIR,),
        ),
    ),
)

DOCS = [KB005, KB006, KB007]
