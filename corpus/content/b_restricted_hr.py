"""KB-025 Salary Bands FY25 and KB-026 Performance Calibration Notes (DOCX, hr). Restricted
documents (T5): the band figures and the rating decisions are answerable only from these files.
The public pay-grades overview in KB-032 names the same grades and has no figures.

All figures are invented. No person is named: cases in KB-026 are labelled A, B, C.
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, Para

# ---------------------------------------------------------------------------------- KB-025
KB025 = DocSpec(
    doc_id="KB-025",
    title="Salary Bands FY25",
    fmt="docx",
    acl=("hr",),
    family="Pay bands",
    version="FY25",
    status="current",
    effective_from="2025-01-01",
    owner="People Operations",
    review_due="2026-01-31",
    traps=("T5",),
    blocks=(
        Heading(1, "Handling"),
        Para(
            "This document lists the pay bands for the financial year FY25 and the rules for using them. It is for People Operations and for operations managers who set pay for their own depot staff. It is not for staff or candidates. All amounts are base pay in EUR for a full-time year, before any allowance."
        ),
        Heading(1, "Who the bands cover"),
        Para(
            "The bands apply to permanent and fixed-term staff at all depots and at head office. Agency staff and contractors are not paid through the bands. Part-time staff are paid the same share of the band as their share of full-time hours, and the figures in this document are always for a full-time year."
        ),
        Heading(1, "How the bands work"),
        Para(
            "Each pay band has a minimum, a midpoint and a maximum. The midpoint is the pay that Kestrel regards as fair for a person who does the job fully and has some experience in it. The range spread, which is the gap between the minimum and the maximum, is about a quarter of the midpoint for most bands and wider for the manager bands."
        ),
        Para(
            "People Operations also tracks the compa-ratio of each person, which is the person's pay divided by the midpoint of the band. A compa-ratio below 0.85 is a reason to ask whether the person is still in the right band or is underpaid for the work they do."
        ),
        Heading(1, "Operator bands"),
        Bullets(
            (
                "Band O1: range 28,400 to 33,600 EUR a year, midpoint 31,000 EUR.",
                "Band O2: range 31,800 to 37,200 EUR a year, midpoint 34,500 EUR.",
                "Band O3: range 35,000 to 41,000 EUR a year, midpoint 38,000 EUR.",
            )
        ),
        Heading(1, "Technician bands"),
        Bullets(
            (
                "Band T1: range 36,500 to 43,500 EUR a year, midpoint 40,000 EUR.",
                "Band T2: range 41,000 to 49,000 EUR a year, midpoint 45,000 EUR.",
                "Band T3: range 47,000 to 57,000 EUR a year, midpoint 52,000 EUR.",
            ),
            facts=(
                Fact(
                    "F-KB025-01",
                    "Band T3: range 47,000 to 57,000 EUR a year, midpoint 52,000 EUR.",
                ),
            ),
        ),
        Heading(1, "Supervisor and manager bands"),
        Bullets(
            (
                "Band S1: range 44,000 to 53,000 EUR a year, midpoint 48,500 EUR.",
                "Band S2: range 50,000 to 60,000 EUR a year, midpoint 55,000 EUR.",
                "Band M1: range 58,000 to 70,000 EUR a year, midpoint 64,000 EUR.",
                "Band M2: range 68,000 to 82,000 EUR a year, midpoint 75,000 EUR.",
            ),
            facts=(
                Fact(
                    "F-KB025-02",
                    "Band M2: range 68,000 to 82,000 EUR a year, midpoint 75,000 EUR.",
                ),
            ),
        ),
        Heading(1, "Moving between bands"),
        Para(
            "A person moves to a higher band through a promotion and not through a pay rise. A promotion needs a nomination from the depot manager and the agreement of People Operations. A person who is promoted is placed at no less than the minimum of the new band and normally receives a rise of at least the gap between the old and the new minimum."
        ),
        Heading(1, "Market data"),
        Para(
            "People Operations compares the bands with published pay data for road freight and warehousing each autumn. The FY25 midpoints were set at the median of that data for the nearest job. They were adjusted upwards for jobs that need a refrigeration certificate, because such staff are hard to hire and easy to lose."
        ),
        Heading(1, "Setting pay for a new hire"),
        Para(
            "A new hire may be offered no more than the midpoint of the band without approval from the People Operations director. An offer above the midpoint needs a written reason, such as a scarce skill or a competing offer that the candidate can show.",
            facts=(
                Fact(
                    "F-KB025-03",
                    "A new hire may be offered no more than the midpoint of the band without approval from the People Operations director.",
                ),
            ),
        ),
        Heading(1, "Yearly pay review"),
        Para(
            "The merit budget for FY25 is 3.5 percent of base pay for each depot team. The depot manager divides it between staff according to their rating and their compa-ratio. A person who is at the maximum of the band cannot receive a merit rise that takes pay above it and may be given a one-time lump sum instead.",
            facts=(
                Fact(
                    "F-KB025-04",
                    "The merit budget for FY25 is 3.5 percent of base pay for each depot team.",
                ),
            ),
        ),
        Heading(1, "Allowances"),
        Para(
            "Night shift work carries an allowance of 12 percent of base pay for the hours worked between 22:00 and 06:00. The allowance is not part of the band and is not counted when the compa-ratio is calculated. Staff on call outside their shift receive a flat weekly allowance that is set each year by People Operations.",
            facts=(
                Fact(
                    "F-KB025-05",
                    "Night shift work carries an allowance of 12 percent of base pay for the hours worked between 22:00 and 06:00.",
                ),
            ),
        ),
        Heading(1, "Calendar and records"),
        Para(
            "The yearly pay review takes effect on the first day of April. People Operations keeps the band table in one place and gives each depot manager an extract for their own staff. Extracts are dated, and a manager who holds an older extract should ask for the current one before an offer is made."
        ),
        Heading(1, "Questions"),
        Para(
            "Questions about a band go to People Operations. Depot managers should not discuss the figures of other depots with their staff, and should not give a person the midpoint of a band as a promise."
        ),
        Heading(1, "Exceptions"),
        Para(
            "A band can be changed for one person only with the agreement of the depot manager, the People Operations director and the finance business partner. The change is noted in the person's file with the reason. Pay that is held above the maximum of a band after a band review is called red-circled pay. It is frozen until the band catches up."
        ),
    ),
)

# ---------------------------------------------------------------------------------- KB-026
KB026 = DocSpec(
    doc_id="KB-026",
    title="Performance Calibration Notes",
    fmt="docx",
    acl=("hr",),
    family="Calibration notes",
    version="FY25 mid-year",
    status="current",
    effective_from="2025-07-21",
    owner="People Operations",
    review_due="2026-01-31",
    traps=("T5",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "These notes record what the mid-year ratings panel decided for the operations and technician teams. The panel compares the ratings proposed by depot managers so that two people who did similar work receive a similar rating, wherever they work. The notes are confidential to People Operations and to the managers who sat on the panel."
        ),
        Heading(1, "Preparation"),
        Para(
            "Each depot manager sent a rating proposal and a short note of evidence for every person two weeks before the panel met. The chair read all of them and marked the cases where two proposals for similar work differed by more than one rating. Those cases were taken first."
        ),
        Heading(1, "Who took part"),
        Para(
            "The panel had the head of People Operations as chair, four depot managers, the telemetry engineering lead and one observer from the finance team. Cases were presented by the depot manager who proposed the rating. A manager did not speak on the rating of their own team member when that person also reported to someone else on the panel."
        ),
        Heading(1, "Rating scale and distribution"),
        Para(
            "Ratings run from 1 to 5. Rating 3, meets expectations, was confirmed as the expected rating for most staff. Rating 5 is kept for work that changed how a depot runs, and rating 1 is used only with a written improvement plan.",
            facts=(
                Fact(
                    "F-KB026-01",
                    "Rating 3, meets expectations, was confirmed as the expected rating for most staff.",
                ),
            ),
        ),
        Para(
            "The panel agreed to limit the top rating to 12 percent of each depot team. A depot manager who wants more people at the top rating must bring the extra cases to the panel with evidence. Smaller teams may round the share up to one person.",
            facts=(
                Fact(
                    "F-KB026-02",
                    "The panel agreed to limit the top rating to 12 percent of each depot team.",
                ),
            ),
        ),
        Para(
            "A case is settled by discussion, and a vote is taken only when the panel cannot agree. The chair records the reason for every change to a proposed rating. A rating is not changed unless the depot manager has heard the reason."
        ),
        Bullets(
            (
                "Rating 1: below expectations, with a written improvement plan.",
                "Rating 2: partly meets expectations, with a coaching plan.",
                "Rating 3: meets expectations.",
                "Rating 4: often exceeds expectations in a way that others notice.",
                "Rating 5: changed how a depot runs.",
            )
        ),
        Heading(1, "Cases discussed"),
        Bullets(
            (
                "Case A: an operator at Depot Nord was proposed for rating 5. The panel lowered it to rating 4 because the extra work was done during a quiet season and the effect on the depot was small.",
                "Case B: a technician at Depot Sued was proposed for grade T3. The panel held the nomination back until the next cycle because the evidence covered less than a full year of work.",
                "Case C: a supervisor was proposed for rating 2 after two missed audits. The panel kept rating 2 and asked for a coaching plan from the depot manager.",
                "Case D: a technician at Depot Nord asked to move to day shift for family reasons. The panel noted that the request is not a rating matter and passed it to the depot manager.",
            ),
            facts=(
                Fact(
                    "F-KB026-03",
                    "Case B: a technician at Depot Sued was proposed for grade T3.",
                ),
            ),
        ),
        Heading(1, "Patterns the panel noticed"),
        Para(
            "Ratings for night shift staff were on average lower than ratings for day shift staff, although their task lists were the same. The panel asked People Operations to review the rating guide, because night staff are seen less often by their depot manager and the guide leans on what the manager has seen.",
            facts=(
                Fact(
                    "F-KB026-04",
                    "Ratings for night shift staff were on average lower than ratings for day shift staff, although their task lists were the same.",
                ),
            ),
        ),
        Para(
            "Technicians who were new to the company were rated lower than expected when their manager had only worked with them for a few weeks. The panel agreed that a manager with such a short view should ask the previous manager or the team lead for input before proposing a rating."
        ),
        Heading(1, "Promotion nominations"),
        Para(
            "Four nominations were put to the panel. Two were approved, one was held back and one was declined with a written reason that the depot manager will pass to the person. Approved nominations take effect from the next pay cycle and are passed to People Operations to place the person in the new band."
        ),
        Heading(1, "Telling people"),
        Para(
            "Ratings are not shared with managers outside the panel. A person is told the rating by their depot manager, with the reason, within a few days of the panel. The depot manager should not say that the panel lowered a rating unless the person asks, and then should explain the reason that the chair recorded."
        ),
        Para(
            "Several managers said that the proposals took too long to write. The chair will test a shorter form at the year-end round and will compare the quality of the evidence with this round."
        ),
        Heading(1, "Actions"),
        Bullets(
            (
                "People Operations reviews the rating guide for night shift staff before the year-end round.",
                "Depot managers send written evidence for every rating 5 proposal at least a week before the panel meets.",
                "The chair sends the outcome of each case to the depot manager, and the depot manager tells the person.",
            )
        ),
    ),
)

DOCS: list[DocSpec] = [KB025, KB026]
