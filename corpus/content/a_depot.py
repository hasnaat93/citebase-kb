"""KB-011 and KB-013: the depot power failure playbook and the 2024 holiday peak capacity plan.

KB-011 holds two look-alikes of other documents: a backup battery that lasts 45 hours (the same
number as the 45 minute pre-cool in KB-006, different unit, L2) and the shift lead
acknowledgement time at Depot Sued, 15 minutes (the same subject as Depot Nord in KB-002, L3).
KB-013 is current in status but its Effective to date has passed and no document succeeds it (T4).
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, Para

# ------------------------------------------------------------------ KB-011 (DOCX, public)
K11_BATTERY = Fact(
    "F-KB011-01",
    "The backup battery lasts 45 hours on a full charge and runs the cold room controls and the "
    "alarm board.",
)
K11_SUED = Fact(
    "F-KB011-02",
    "At Depot Sued the shift lead acknowledges a cold room alarm within 15 minutes.",
)
K11_DOORS = Fact(
    "F-KB011-03",
    "During a power failure the cold room doors stay shut except for urgent moves approved by "
    "the shift lead.",
)
K11_CALL = Fact(
    "F-KB011-04",
    "The shift lead calls the facilities duty contact as soon as mains power is lost to any "
    "cold room.",
)
K11_GEN = Fact(
    "F-KB011-05",
    "The generator powers the cold rooms and the dock lights but does not power the dock "
    "levellers.",
)
K11_SHORE = Fact(
    "F-KB011-06",
    "Reefer trailers on shore power are moved to their own fuel supply when the dock loses power.",
)

KB011 = DocSpec(
    doc_id="KB-011",
    title="Depot Power Failure Playbook",
    fmt="docx",
    acl=("public",),
    family="depot-power-failure",
    version="1.2",
    status="current",
    effective_from="2024-11-01",
    owner="Depot Facilities",
    review_due="2026-11-01",
    traps=("L2-lookalike", "L3-lookalike"),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This playbook tells depot shift leads, dock staff and facilities staff what to do "
            "when a depot loses mains power. It covers the first minutes, the use of the backup "
            "battery and the generator, the care of cold rooms and reefer trailers and the "
            "return to normal. It applies to all depots. Local notes add the position of switches "
            "and the generator connection at each site."
        ),
        Heading(1, "What a power failure does"),
        Para(
            "Loss of mains power stops the refrigeration plant for the cold rooms, the dock "
            "lights, the dock levellers and the shore power posts that feed reefer trailers on "
            "the dock. Cold rooms warm slowly if the doors stay shut. They warm quickly if the "
            "doors are opened, so the main rule of the playbook is to keep the doors shut."
        ),
        Heading(1, "First actions"),
        Bullets(
            (
                f"{K11_CALL.sentence}",
                "The shift lead tells the dock lead and the yard staff that power is lost.",
                "Dock staff close every cold room door and every trailer door that can safely be "
                "closed.",
                "The shift lead checks the alarm board. It runs on the backup battery.",
                "The shift lead starts a power failure entry in the shift log.",
            ),
            facts=(K11_CALL,),
        ),
        Heading(1, "Backup battery"),
        Para(
            f"{K11_BATTERY.sentence} The battery does not run the refrigeration plant. It keeps "
            "the controls and the board alive so that the depot can see temperatures while the "
            "plant is off. A battery that has not been fully charged lasts for a shorter time. "
            "Facilities staff check the battery charge each month and record it.",
            facts=(K11_BATTERY,),
        ),
        Heading(1, "Cold rooms"),
        Para(
            f"{K11_DOORS.sentence} Each urgent move is written in the shift log with the reason "
            "and the time. A move is urgent when product would be lost without it, and is not "
            "urgent because a customer is waiting.",
            facts=(K11_DOORS,),
        ),
        Para(
            "The shift lead reads the cold room temperatures from the board at regular "
            "intervals and writes them in the log. The board marks a room that has crossed its "
            "band. A room that has crossed its band is reported to the quality team, which "
            "decides what happens to the stock."
        ),
        Heading(2, "Alarms during a power failure"),
        Para(
            "A power failure raises many alarms at once. The shift lead acknowledges them in "
            f"groups, starting with the rooms that hold pharma or frozen stock. {K11_SUED.sentence} "
            "The board shows which alarms are acknowledged and by whom.",
            facts=(K11_SUED,),
        ),
        Heading(1, "Generator"),
        Para(
            f"{K11_GEN.sentence} Dock work that needs a leveller waits until mains power is "
            "back or the trailer is loaded by hand at floor level. Generator fuel is checked by "
            "facilities staff and the level is written in the log at the start of each shift.",
            facts=(K11_GEN,),
        ),
        Heading(2, "Reconnecting the cold rooms"),
        Heading(3, "Order of opening"),
        Para(
            "Facilities staff connect the generator and tell the shift lead when the cold rooms "
            "have power again. The shift lead then asks staff to open doors again, one room at "
            "a time, starting with the room that is warmest."
        ),
        Heading(1, "Reefer trailers on the dock"),
        Para(
            f"{K11_SHORE.sentence} The driver or the dock lead starts the unit on its own "
            "supply and checks that it runs. A trailer whose unit will not run is reported to the "
            "fleet desk at once, and the quality team is told what load it holds.",
            facts=(K11_SHORE,),
        ),
        Heading(1, "Return to normal"),
        Para(
            "When mains power is back, facilities staff check the plant before it is restarted "
            "in full. The shift lead confirms that the cold room temperatures are heading back "
            "toward their bands, that the alarm board shows no new faults and that trailers are "
            "back on shore power. The power failure entry in the log is closed with the times "
            "and the actions taken."
        ),
        Heading(1, "Customers"),
        Para(
            "Support agents who take calls during a power failure give customers the facts that "
            "are known: the depot, the time power was lost and whether the cold rooms are on "
            "backup power. They do not forecast when power will return. The depot passes "
            "updates to the support desk through the shift lead."
        ),
        Heading(1, "Roles"),
        Bullets(
            (
                "The shift lead runs the response and keeps the log.",
                "The dock lead closes doors, checks trailers and moves staff to where they are "
                "needed.",
                "Facilities staff manage the generator and the plant.",
                "The quality team decides what happens to any product that crossed its band.",
            )
        ),
        Heading(1, "Drills"),
        Para(
            "Each depot runs a power failure drill once a year. The drill covers the call to "
            "facilities, the closing of doors and the reading of the board on battery. The "
            "depot operations manager writes down what the drill found and sends it to the "
            "owner of this playbook."
        ),
        Heading(1, "After the event"),
        Para(
            "The depot operations manager reviews every power failure within the week and "
            "writes a short note for the facilities team. The note says what worked, what did "
            "not and what should change in the local note. Changes to this playbook go to the "
            "owner named in the control block."
        ),
    ),
)

# ------------------------------------------------------------------ KB-013 (DOCX, ops)
K13_WINDOW = Fact(
    "F-KB013-01",
    "The holiday peak runs from 2024-11-25 to 2025-01-05.",
)
K13_TRAILERS = Fact(
    "F-KB013-02",
    "Kestrel hires 40 partner reefer trailers for the holiday peak.",
)
K13_WAVE = Fact(
    "F-KB013-03",
    "Each depot adds an evening dock wave during the holiday peak.",
)
K13_LEAVE = Fact(
    "F-KB013-04",
    "Annual leave is not approved for dock staff during the holiday peak, apart from "
    "agreed exceptions.",
)
K13_REVIEW = Fact(
    "F-KB013-05",
    "The depot operations manager reviews capacity against bookings every Monday during the "
    "holiday peak.",
)

KB013 = DocSpec(
    doc_id="KB-013",
    title="Holiday Peak Capacity Plan",
    fmt="docx",
    acl=("ops",),
    family="capacity-plan",
    version="2024.1",
    status="current",
    effective_from="2024-11-01",
    effective_to="2025-01-31",
    owner="Network Planning",
    traps=("T4-outdated",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This plan sets out how Kestrel adds capacity for the holiday peak. It tells depot "
            "operations managers how many extra trailers, shifts and dock waves to expect, who "
            "approves them and how capacity is reviewed while the peak is running. It covers the "
            "peak of the winter holidays and the weeks that follow."
        ),
        Heading(1, "The peak"),
        Para(
            f"{K13_WINDOW.sentence} Bookings begin to rise a week before the first date and fall "
            "off in the second week of January. The planning team expects the busiest days to "
            "be the last working days before the main holidays, when customers move stock to "
            "shops in advance.",
            facts=(K13_WINDOW,),
        ),
        Heading(1, "Extra capacity"),
        Heading(2, "Trailers"),
        Para(
            f"{K13_TRAILERS.sentence} The partner trailers are shared out across the depots in "
            "proportion to their forecast bookings. Each partner trailer goes through the "
            "pre-trip inspection before its first load, and its sensors are paired in Kestrel "
            "Fleet Telemetry before it carries cold product.",
            facts=(K13_TRAILERS,),
        ),
        Heading(2, "Dock waves"),
        Para(
            f"{K13_WAVE.sentence} The wave uses the quiet slots in the Dock Scheduler and is "
            "staffed by a mix of staff on overtime and agency staff who have completed the "
            "depot induction. The wave runs only if the day's bookings need it.",
            facts=(K13_WAVE,),
        ),
        Heading(2, "Staffing"),
        Para(
            f"{K13_LEAVE.sentence} Overtime is offered to dock staff in turn and is recorded by "
            "the shift lead. Agency staff do not work alone in cold rooms.",
            facts=(K13_LEAVE,),
        ),
        Para(
            "Annual leave rules are held by the people team. The facts stated here describe "
            "operations planning only."
        ),
        Heading(1, "Review during the peak"),
        Para(
            f"{K13_REVIEW.sentence} The review compares booked loads with dock slots, trailers "
            "and staff for the coming week. Depots that are short of capacity ask the network "
            "planner for help with transfers between depots. Depots that are ahead of plan "
            "offer trailers and staff to others.",
            facts=(K13_REVIEW,),
        ),
        Heading(1, "Forecast"),
        Para(
            "The planning team forecast bookings for the peak at 22 percent above the level of "
            "the preceding October. The forecast is built from the standing orders of regular "
            "customers and the growth seen in the previous winter. It is a planning figure and "
            "not a promise, and it is revised each week."
        ),
        Heading(1, "Allocation by depot"),
        Bullets(
            (
                "Depots with the largest cold room capacity receive the largest share of the "
                "partner trailers.",
                "Depots that serve retail distribution centres add the evening dock wave first.",
                "Smaller depots are paired with a larger one nearby for transfers.",
            )
        ),
        Heading(1, "Dock slot targets"),
        Para(
            "Coordinators release extra slots for reefer trailers one week ahead and watch "
            "the share of slots that are booked. Slots that are not booked three days ahead are "
            "offered to ambient loads, so that the dock does not stand idle."
        ),
        Heading(1, "Communication"),
        Para(
            "The network planner sends a short weekly note to every depot operations manager "
            "with the forecast, the trailers allocated and any changes to the plan. Depots "
            "answer with their own figures for dock slots used. Customers with standing orders "
            "are told about extra waves by the account team."
        ),
        Heading(1, "Assumptions"),
        Bullets(
            (
                "No depot is closed during the peak.",
                "Partner trailers arrive in the week before the peak starts.",
                "Fuel supply and shore power are available at every depot.",
                "Staff availability follows the roster agreed in October.",
            )
        ),
        Heading(1, "Risks"),
        Bullets(
            (
                "Partner trailers may arrive late and push inspection into the busiest days.",
                "A cold snap or a storm can close roads and delay trailers across several depots.",
                "A power failure at a depot in the peak affects far more freight than in a "
                "normal week.",
                "Overtime builds fatigue. Shift leads watch for it and report it to the depot "
                "operations manager.",
            )
        ),
        Heading(1, "After the peak"),
        Para(
            "Partner trailers are returned in the first weeks of January once the bookings have "
            "fallen. The network planner collects the figures for bookings, dock slots used and "
            "partner trailer days. These figures are the basis for the next plan."
        ),
    ),
)

DOCS = [KB011, KB013]
