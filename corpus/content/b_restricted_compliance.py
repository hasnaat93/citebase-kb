"""KB-027 Postmortem: Gateway Credential Exposure, KB-028 Internal Audit Findings Q2,
KB-029 Key Customer Terms: Alder Valley Dairy and KB-030 Security Controls Matrix (compliance).
Restricted documents (T5). Each holds facts that exist nowhere else in the corpus:
  KB-027 the root cause of the exposure;
  KB-029 the customer notification time and the other customer terms;
  KB-028 and KB-030 the audit ratings and the control details.
The public neighbours are the generic key rotation sentence in KB-024 and the generic excursion
procedure. Restricted titles, ids and the customer name appear in no other document.
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, PageBreak, Para

# ---------------------------------------------------------------------------------- KB-027
KB027 = DocSpec(
    doc_id="KB-027",
    title="Postmortem: Gateway Credential Exposure",
    fmt="pdf",
    acl=("compliance",),
    family="Incident postmortem",
    version="1.0",
    status="current",
    effective_from="2025-09-08",
    owner="Platform Security team",
    review_due="2026-03-31",
    traps=("T5",),
    blocks=(
        Heading(1, "Summary"),
        Para(
            "In August 2025 a service token for the depot gateway was found in a place where outsiders could read it. The token let its holder read the status endpoint of the gateway fleet. It did not allow any change to a gateway, a trailer or a reading. The token was switched off on the day it was found and replaced two days later."
        ),
        Para(
            "The exposed token was usable for nine days before it was found. During that time the gateway log shows no request that used it from outside the Kestrel network ranges.",
            facts=(
                Fact(
                    "F-KB027-01", "The exposed token was usable for nine days before it was found."
                ),
            ),
        ),
        Heading(1, "Impact"),
        Para(
            "No customer readings were changed, and the token gave read access to the gateway status endpoint only. No customer was told, because no customer data was reachable with the token. The Platform Security team judged the event to be an exposure and not a breach, and the compliance office agreed.",
            facts=(
                Fact(
                    "F-KB027-02",
                    "No customer readings were changed, and the token gave read access to the gateway status endpoint only.",
                ),
            ),
        ),
        Heading(1, "Timeline"),
        Bullets(
            (
                "At 09:12 UTC on the day of discovery an outside researcher reported the leaked secret through the public security mailbox.",
                "At 09:40 UTC the on-call security engineer confirmed that the value was a live gateway token.",
                "At 09:55 UTC the token was switched off and the gateway log for the previous nine days was exported for review.",
                "By the end of the second day after discovery a new token was issued and the depot gateways had picked it up.",
            )
        ),
        PageBreak(),
        Heading(1, "Background"),
        Para(
            "The telemetry-gateway repository holds the software that runs on the depot gateways and the scripts that build and test it. It was written partly by an outside contractor in the first half of 2025 and was handed over to the Fleet Telemetry team in June. The gateway service token lets a fleet tool ask each depot gateway for its status, and the token was created for that tool."
        ),
        Heading(1, "Root cause"),
        Para(
            "The root cause was a gateway service token that had been committed to a build script in the telemetry-gateway repository and was never rotated after the contractor handover. The contractor who wrote the script had placed the token in the file to make a local test pass. The handover checklist listed the repository but did not list the secrets that the repository used.",
            facts=(
                Fact(
                    "F-KB027-03",
                    "The root cause was a gateway service token that had been committed to a build script in the telemetry-gateway repository and was never rotated after the contractor handover.",
                ),
            ),
        ),
        Heading(1, "Contributing factors"),
        Para(
            "None of these factors alone would have caused the exposure. Together they left a live secret in a public place for more than a week."
        ),
        Bullets(
            (
                "The repository had been mirrored to a hosting area with a public link for a short demonstration and was never set back to private.",
                "The secret scanner ran on new code only. It did not scan the history of the repository, so the old commit was never examined.",
                "The token had no expiry date, so nothing forced a renewal after the contractor left.",
            )
        ),
        Heading(1, "Detection"),
        Para(
            "An outside researcher reported the leaked secret through the public security mailbox. Kestrel monitoring did not notice the exposure. The mirror had no alert, and the gateway log had no rule for the use of a token from an unknown address.",
            facts=(
                Fact(
                    "F-KB027-04",
                    "An outside researcher reported the leaked secret through the public security mailbox.",
                ),
            ),
        ),
        Heading(1, "Review of the gateway log"),
        Para(
            "The review of the nine days of log found that every request that used the token came from the Kestrel monitoring tool. The review looked at the address, the time and the path of each request. The Platform Security team also checked that the gateway status endpoint had not been used to find the names of customers or trailers."
        ),
        Heading(1, "What went well"),
        Para(
            "The on-call engineer treated the report as real before it was checked. The token was switched off within an hour of the report. The gateway log was kept long enough to answer the question of whether anyone had used the token."
        ),
        Heading(1, "Decision on reporting"),
        Para(
            "The compliance office asked whether the event had to be reported to any customer or authority. The conclusion was that no duty arose, because the token gave access to no personal data and no customer record. The decision and the reasoning were written into the incident ticket."
        ),
        Heading(1, "Telling the teams"),
        Para(
            "A short notice went to the engineering teams on the day the token was replaced. It described what had happened in two sentences and asked each team to check its own build scripts. The replies confirmed that no other live secret was found in a script."
        ),
        PageBreak(),
        Heading(1, "Actions taken"),
        Para(
            "The gateway token has been replaced and build scripts now read secrets from the vault at run time. The repository history was cleaned and the public link was removed. The handover checklist now has a line for every secret that a handed-over repository uses.",
            facts=(
                Fact(
                    "F-KB027-05",
                    "The gateway token has been replaced and build scripts now read secrets from the vault at run time.",
                ),
            ),
        ),
        Bullets(
            (
                "The secret scanner now reads the whole history of a repository when it is first added.",
                "Every gateway token now carries an expiry date.",
                "The gateway log has a rule that raises an alert when a token is used from an address outside the known ranges.",
            )
        ),
        Heading(1, "Follow-up checks"),
        Para(
            "In the weeks after the incident the Platform Security team scanned the history of every repository owned by the Fleet Telemetry team and the Integration Platform team. Two older secrets were found in test files. Both had been replaced already and are no longer valid."
        ),
        Heading(1, "Open items"),
        Bullets(
            (
                "A review of all repositories that outside contractors handed over is still under way.",
                "The public security mailbox now has a named reader on each working day.",
                "The mirror service that created the public link has been removed from the build process.",
            )
        ),
        Heading(1, "Lessons"),
        Para(
            "A secret that is not needed after a handover is still a secret. The cheapest control is an expiry date on every token, because it removes the need for anyone to remember a renewal. A second lesson is that the people who find a mistake first are often outside the company, and a public contact that is read daily is worth keeping."
        ),
        Para(
            "This postmortem blames no person. The contractor followed the checklist that existed, and the checklist was the thing that was wrong."
        ),
    ),
)

# ---------------------------------------------------------------------------------- KB-028
KB028 = DocSpec(
    doc_id="KB-028",
    title="Internal Audit Findings Q2",
    fmt="pdf",
    acl=("compliance",),
    family="Internal audit",
    version="Q2 2025",
    status="current",
    effective_from="2025-07-31",
    owner="Internal Audit",
    review_due="2026-01-31",
    traps=("T5",),
    blocks=(
        Heading(1, "Scope"),
        Para(
            "Internal Audit looked at how three depots and the central operations team handle the physical and technical safeguards around the cold chain records. The work took place in the second quarter of 2025. The auditors read procedures, interviewed staff and tested a sample of alarm records, access lists and firmware files. This report lists what they found and what management agreed to do."
        ),
        Heading(1, "Approach"),
        Para(
            "Internal Audit plans its work from a risk list that the audit committee agrees each year. The cold chain records were chosen because customers rely on them and because the last audit of the topic was some years ago. The auditors visited three depots and spent a day at each. At every depot they walked through the control room, the gate office and one dock, and compared what staff said with what the systems showed."
        ),
        Heading(1, "Rating scale"),
        Para(
            "Each finding carries a rating. High means a gap that could let records be changed or lost without anyone noticing. Medium means a gap that weakens a control but is covered by another. Low means a gap in housekeeping with no direct effect on the records."
        ),
        Heading(1, "Findings"),
        Para(
            "Finding AF-Q2-01 is rated high: two depots kept gateway firmware images on a shared drive without access logging. Anyone with a depot login could have replaced an image, and the audit could not show that none had been replaced.",
            facts=(
                Fact(
                    "F-KB028-01",
                    "Finding AF-Q2-01 is rated high: two depots kept gateway firmware images on a shared drive without access logging.",
                ),
            ),
        ),
        Para(
            "Finding AF-Q2-02 is rated medium: the list of active vendor accounts did not match the list of active contracts. Four accounts belonged to contracts that had ended. None had been used since the contract ended, according to the logs.",
            facts=(
                Fact(
                    "F-KB028-02",
                    "Finding AF-Q2-02 is rated medium: the list of active vendor accounts did not match the list of active contracts.",
                ),
            ),
        ),
        Para(
            "The firmware images matter because a gateway installs whatever image it is given. A changed image could make a gateway report false temperatures or hide a door event. The depots kept the images on the drive for convenience, so that technicians could update a gateway without a connection to the central store."
        ),
        PageBreak(),
        Para(
            "Finding AF-Q2-03 is rated low: three depot door sensors were found with the default installer password still set. The sensors are on a closed network, and the auditors saw no sign of misuse. The password is printed in the installer manual.",
            facts=(
                Fact(
                    "F-KB028-03",
                    "Finding AF-Q2-03 is rated low: three depot door sensors were found with the default installer password still set.",
                ),
            ),
        ),
        Para(
            "Finding AF-Q2-04 is rated medium: the paper alarm logbook at one depot had pages with no signature of the person who acknowledged the alarm. The electronic record was complete, but the book is the record that depot staff use first when a customer asks."
        ),
        Para(
            "Finding AF-Q2-05 is rated low: the gate offices at two depots kept visitor sign-in sheets in an unlocked drawer. The sheets hold the names and employers of visitors."
        ),
        Para(
            "The four accounts in AF-Q2-02 were held by staff of a sensor supplier and a reefer service firm. The sponsors had not told the Platform Security team that the work had ended. The audit produced one high, two medium and two low findings in all."
        ),
        Heading(1, "What was tested without a finding"),
        Bullets(
            (
                "The auditors tested a sample of alarm records and found that each was acknowledged by a named person.",
                "Temperature logs for the sampled loads matched the readings stored in Fleet Telemetry.",
                "Backup restores for the telemetry history worked in the test that the auditors watched.",
            )
        ),
        Heading(1, "Limits of the audit"),
        Para(
            "The audit did not test the mobile network used by the gateways, the software of the reefer units or the systems of customers. It tested a sample, so it cannot show that no other gaps exist. Control room staff at all three depots knew whom to call at night, but the auditors did not test the call lists in detail."
        ),
        Heading(1, "Management response"),
        Para(
            "Management accepted all findings. The closing date for the high rated finding is 2025-10-31, and the other findings are due by the end of the year. The owner of each action is named in the action plan held by the compliance office.",
            facts=(
                Fact(
                    "F-KB028-04",
                    "The closing date for the high rated finding is 2025-10-31, and the other findings are due by the end of the year.",
                ),
            ),
        ),
        Heading(1, "Action plan"),
        Bullets(
            (
                "AF-Q2-01: Fleet Telemetry moves the firmware images to the signed release store and switches on access logging.",
                "AF-Q2-02: Platform Security removes the accounts of ended contracts and compares the two lists again.",
                "AF-Q2-03: Depot technicians set a new password on every door sensor, and the installer manual is changed.",
                "AF-Q2-04: Depot managers ask for a signature on every alarm entry in the paper logbook.",
                "AF-Q2-05: Gate offices keep the sign-in sheets in a locked drawer or replace them with a screen.",
            )
        ),
        Heading(1, "Distribution"),
        Para(
            "This report goes to the audit committee, the head of operations and the compliance office. It is not shared outside Kestrel."
        ),
        Heading(1, "Follow-up"),
        Para(
            "Internal Audit will check the closed findings in the next quarter and will report any that are overdue to the audit committee. A finding that is closed without evidence is reopened. Evidence means a screenshot, a log extract or a signed form, not a statement that the work is done."
        ),
    ),
)

# ---------------------------------------------------------------------------------- KB-029
KB029 = DocSpec(
    doc_id="KB-029",
    title="Key Customer Terms: Alder Valley Dairy",
    fmt="docx",
    acl=("compliance",),
    family="Customer terms Alder Valley",
    version="2.0",
    status="current",
    effective_from="2025-03-01",
    owner="Commercial Compliance",
    review_due="2026-02-28",
    traps=("T5",),
    blocks=(
        Heading(1, "Parties and scope"),
        Para(
            "This summary records the special terms that Kestrel Cold Logistics has agreed with Alder Valley Dairy, a dairy producer that ships chilled milk and cream from two production sites. The terms apply on top of the standard carriage conditions. Where the two differ, these terms prevail for loads that belong to this customer."
        ),
        Heading(1, "Background"),
        Para(
            "Alder Valley Dairy has been a Kestrel customer since 2021 and ships on most weekdays. Its loads leave the two production sites and go to retail distribution centres in the north of the country. The customer values the cold chain record at least as much as the delivery time, because its own customers ask for it."
        ),
        Heading(1, "Pickup and loading"),
        Para(
            "Loads are collected at the production sites at the times agreed in the weekly plan. The driver checks the pre-cool temperature of the trailer before loading and writes it on the pickup form. A load is not accepted if the trailer has not reached the pre-cool temperature, and the customer's dispatcher is told at once."
        ),
        Heading(1, "Excursion notification"),
        Para(
            "Kestrel must notify the customer's duty contact within 45 minutes of a confirmed excursion. The time runs from the moment the depot or the telemetry team confirms that the load left its agreed temperature range, not from the first alarm. The notice is given by phone and is confirmed by email on the same day.",
            facts=(
                Fact(
                    "F-KB029-01",
                    "Kestrel must notify the customer's duty contact within 45 minutes of a confirmed excursion.",
                ),
            ),
        ),
        Para(
            "A load that has had a confirmed excursion is held at the depot until the customer's duty contact decides whether to accept it. Kestrel does not forward, reroute or release the load before that decision.",
            facts=(
                Fact(
                    "F-KB029-02",
                    "A load that has had a confirmed excursion is held at the depot until the customer's duty contact decides whether to accept it.",
                ),
            ),
        ),
        Para(
            "A door-open alarm that clears by itself without leading to an excursion needs no notice to the customer. Kestrel writes it into the load notes so that it can be shown at an audit. The customer is told only when an excursion is confirmed, or when the customer's own data logger shows that the load left the agreed range.",
        ),
        Heading(1, "Temperature range and records"),
        Para(
            "Chilled milk and cream travel with a setpoint of 2 C to 4 C. The agreed range is 1 C to 5 C. Kestrel delivers the full temperature log of a load to the customer within 24 hours of delivery. The log is a file that lists every reading.",
            facts=(
                Fact(
                    "F-KB029-03",
                    "Kestrel delivers the full temperature log of a load to the customer within 24 hours of delivery.",
                ),
            ),
        ),
        Para(
            "Each month Kestrel sends the customer's quality manager a summary of the excursions and alarms on the customer's loads. The summary lists the load, the depot, the type of event and the action taken."
        ),
        Heading(1, "Customer data loggers"),
        Para(
            "The customer may send its own data logger with a load. Kestrel does not open, move or switch off the logger. If the logger and the Kestrel probe disagree, the customer's quality manager and Kestrel's compliance officer compare the two records together before an excursion is confirmed or dismissed."
        ),
        Heading(1, "Duty contact"),
        Para(
            "The customer names a duty contact who can be reached by phone at all hours. The customer tells Kestrel at once when the contact changes. Kestrel keeps the number in the depot control room and in the planner's notes for each load, and checks it at the start of every week."
        ),
        Heading(1, "Audit rights"),
        Para(
            "The customer may audit Kestrel's cold chain records for its own loads once a year with 10 working days' notice. The audit covers temperature logs, alarm records and the notification records for any excursion. Records of other customers are not shown.",
            facts=(
                Fact(
                    "F-KB029-04",
                    "The customer may audit Kestrel's cold chain records for its own loads once a year with 10 working days' notice.",
                ),
            ),
        ),
        Heading(1, "Ending the agreement"),
        Para(
            "Either party may end the agreement with 90 days' written notice. Loads that are already on the road when the notice ends are carried to their destination under these terms.",
            facts=(
                Fact(
                    "F-KB029-05", "Either party may end the agreement with 90 days' written notice."
                ),
            ),
        ),
        Heading(1, "Seals and incidents on the road"),
        Para(
            "Trailers for this customer are sealed at the production site. The seal number is written on the pickup form and checked at delivery. A broken or missing seal is reported to the duty contact in the same way as an excursion. When a trailer alarm sounds on the road, the driver phones the depot control room, which tells the customer's dispatcher only if the alarm becomes a confirmed excursion. Kestrel does not divert a load on its own."
        ),
        Heading(1, "Holiday periods and staff briefing"),
        Para(
            "Before public holidays the customer sends a special plan, and Kestrel confirms it in writing before the first holiday. Depot staff who handle this customer's loads are shown a one-page summary of these terms, and the summary is kept in the control room."
        ),
        Heading(1, "Disagreements and changes"),
        Para(
            "A disagreement about a confirmed excursion goes first to the customer's quality manager and to Kestrel's head of compliance, who try to settle it in a meeting. Only after that is it passed to the lawyers of each side. Changes to these terms need the written agreement of both parties, and depot staff do not agree to changes on the phone."
        ),
        Heading(1, "Contacts"),
        Para(
            "Questions about these terms go to the Commercial Compliance team. Depot staff who are unsure whether a load belongs to this customer should check the planner's notes for the load before they act."
        ),
    ),
)

# ---------------------------------------------------------------------------------- KB-030
KB030 = DocSpec(
    doc_id="KB-030",
    title="Security Controls Matrix",
    fmt="pdf",
    acl=("compliance",),
    family="Security controls",
    version="3.0",
    status="current",
    effective_from="2025-02-17",
    owner="Platform Security team",
    review_due="2026-02-28",
    traps=("T5",),
    blocks=(
        Heading(1, "How to read this matrix"),
        Para(
            "Each line names a control, says what the control requires, names the team that owns it and names the evidence that shows it works. The compliance office uses the matrix when it prepares for an audit. A control without evidence is treated as not in place."
        ),
        Heading(1, "Scope of the matrix"),
        Para(
            "The matrix covers the systems that hold cold chain records: Fleet Telemetry, the depot gateways, the Booking API and the Dock Scheduler. It does not cover office computers, which have their own controls. Owners are teams and not people, so a control keeps its owner when staff change."
        ),
        Heading(1, "Access controls"),
        Bullets(
            (
                "SC-01 | Named accounts | Every account belongs to one person. | Owner: Platform Security | Evidence: account list.",
                "SC-02 | Second factor | Administrator access to the gateway fleet needs a second factor. | Owner: Platform Security | Evidence: login policy export.",
                "SC-03 | Vendor gateway | Outside staff reach Kestrel systems through the vendor gateway only. | Owner: Platform Security | Evidence: gateway connection log.",
            )
        ),
        Heading(1, "Physical controls"),
        Bullets(
            (
                "SC-11 | Control room entry | Depot control rooms are entered with a personal badge and the door log is kept. | Owner: Depot Services | Evidence: door log extract.",
                "SC-12 | Paper records | Alarm logbooks are kept in a locked cabinet when the control room is empty. | Owner: Depot Services | Evidence: depot walk-through note.",
            )
        ),
        PageBreak(),
        Heading(1, "Secrets and keys"),
        Bullets(
            (
                "SC-04 | Secret storage | Gateway service tokens are stored in the vault and never in source code or build scripts. | Owner: Fleet Telemetry | Evidence: scanner report.",
                "SC-05 | Token rotation | Gateway service tokens are rotated every 90 days. | Owner: Fleet Telemetry | Evidence: vault rotation record.",
            ),
            facts=(
                Fact(
                    "F-KB030-01",
                    "SC-04 | Secret storage | Gateway service tokens are stored in the vault and never in source code or build scripts.",
                ),
                Fact(
                    "F-KB030-02",
                    "SC-05 | Token rotation | Gateway service tokens are rotated every 90 days.",
                ),
            ),
        ),
        Para(
            "The rotation period is a compromise between the work of changing a token on every gateway and the time a leaked token stays useful. The period is checked each year and is shortened if an incident shows that it is too long."
        ),
        Heading(1, "Data protection"),
        Bullets(
            (
                "SC-06 | Firmware images | Gateway firmware images are kept in the signed release store with access logging. | Owner: Fleet Telemetry | Evidence: store access log.",
                "SC-07 | Telemetry backup | Telemetry history is backed up each night and a restore test is run each quarter. | Owner: Platform Operations | Evidence: restore test record.",
                "SC-08 | Depot network | Depot sensor networks are separated from office networks. | Owner: Platform Operations | Evidence: network diagram and firewall export.",
            ),
            facts=(
                Fact(
                    "F-KB030-03",
                    "SC-07 | Telemetry backup | Telemetry history is backed up each night and a restore test is run each quarter.",
                ),
            ),
        ),
        PageBreak(),
        Heading(1, "Customer data and incidents"),
        Bullets(
            (
                "SC-09 | Bulk export | A customer data export of more than 10,000 readings needs written approval from a compliance officer. | Owner: Commercial Compliance | Evidence: approval form.",
                "SC-10 | Incident reporting | A suspected exposure of a secret is reported to the on-call security engineer at once. | Owner: Platform Security | Evidence: incident ticket.",
            ),
            facts=(
                Fact(
                    "F-KB030-04",
                    "SC-09 | Bulk export | A customer data export of more than 10,000 readings needs written approval from a compliance officer.",
                ),
            ),
        ),
        Heading(1, "Monitoring"),
        Bullets(
            (
                "SC-13 | Token use alerts | Use of a gateway service token from an unknown address raises an alert to the on-call security engineer. | Owner: Platform Security | Evidence: alert rule export.",
                "SC-14 | Log keeping | Gateway and access logs are kept for 13 months. | Owner: Platform Operations | Evidence: log store settings.",
            )
        ),
        Heading(1, "Evidence and testing"),
        Para(
            "The owner of a control collects the evidence and hands it to the compliance office before each audit. A screenshot must show the date. The compliance office tests a control by checking its evidence for a sample of dates and tells the owner the result in writing. Each control is then rated as in place, partly in place or not in place. The rating comes from the compliance office and not from the owner."
        ),
        Heading(1, "Controls with known gaps"),
        Para(
            "Control SC-08 is in place at all depots, but the network diagram for Depot Sued is out of date. The gap is tracked in the action plan of the compliance office and has no owner other than the Platform Operations team.",
            facts=(
                Fact(
                    "F-KB030-05",
                    "Control SC-08 is in place at all depots, but the network diagram for Depot Sued is out of date.",
                ),
            ),
        ),
        Heading(1, "Other documents"),
        Para(
            "The matrix points to the Vendor Access Policy for the rules on outside staff and to the excursion procedure for the steps that customers see. It does not repeat them."
        ),
        Heading(1, "Changes to this matrix"),
        Para(
            "The owner of a control proposes a change in writing to the compliance office. The change takes effect when the compliance office accepts it and the new version of the matrix is published. Older versions are kept for the audit trail."
        ),
    ),
)

DOCS: list[DocSpec] = [KB027, KB028, KB029, KB030]
