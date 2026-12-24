"""KB-018 Telemetry API v2 Reference, KB-019 Telemetry API v1 Reference (deprecated) and KB-024
Release Notes 2025.3. Traps: T1 declared supersession (KB-019 by KB-018), T3 conflict B between
KB-018 and KB-024 (the date Telemetry API v1 stops), the 60 versus 300 requests per minute
numeric trap (T7), and one generic key rotation sentence in KB-024 (neighbour of a restricted
postmortem, T5).

Neither KB-018 nor KB-024 names the other, so the conflict detector must find the pair by content.
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, Para

OWNER = "Telemetry Platform team"

# ---------------------------------------------------------------------------------- KB-018
KB018 = DocSpec(
    doc_id="KB-018",
    title="Telemetry API v2 Reference",
    fmt="md",
    acl=("support",),
    family="Telemetry API reference",
    version="2.0",
    status="current",
    effective_from="2025-02-03",
    owner=OWNER,
    review_due="2026-08-31",
    supersedes=("KB-019",),
    traps=("T1", "T3-conflict-B", "T7"),
    blocks=(
        Heading(1, "Overview"),
        Para(
            "The Telemetry API gives read access to the readings that Kestrel Fleet Telemetry collects from trailer probes and door sensors. Version 2 is the current version. Support agents use it to look up the last known state of a trailer while a customer is on the phone, and the depot dashboards use it to show the whole yard at once. Every response is JSON and every timestamp is in UTC."
        ),
        Para(
            "This reference replaces the version 1 reference. Field names that changed between the two versions are listed near the end of this page."
        ),
        Heading(1, "Endpoints"),
        Para(
            "All paths start with the base address https://telemetry.kestrel.example/v2 and use the GET method unless stated."
        ),
        Bullets(
            (
                "/trailers lists trailers with their depot and current status.",
                "/trailers/{trailer_id}/readings returns temperature readings for one trailer, newest first.",
                "/trailers/{trailer_id}/door-events returns the door open and door close events for one trailer.",
                "/alarms lists the active and recent alarms for every trailer that the API key can see.",
                "/alarms/{alarm_id}/ack uses the POST method and records that an agent has acknowledged an alarm.",
            )
        ),
        Heading(1, "Query parameters"),
        Bullets(
            (
                "depot limits the trailer list or the alarm list to one depot, written as the depot name.",
                "state limits the alarm list to active alarms or to closed alarms.",
                "from and to limit readings or door events to a time range, written as UTC timestamps.",
                "limit sets how many readings come back in one response, up to the maximum described below.",
                "cursor continues a list from the point where the previous response ended.",
            )
        ),
        Heading(1, "Reading results"),
        Para(
            "A reading request returns at most 500 readings in one response. When more readings exist, the response carries a next_cursor value. Pass it back as the cursor parameter to get the next page. Do not build the cursor yourself, because its format can change without notice.",
            facts=(
                Fact(
                    "F-KB018-01", "A reading request returns at most 500 readings in one response."
                ),
            ),
        ),
        Para(
            "The field temp_c holds the air temperature in degrees Celsius measured at the return-air probe. The field setpoint_c holds the temperature the reefer unit is trying to reach. The field door_state is either open or closed, and recorded_at is the time the trailer made the measurement, not the time the server received it.",
            facts=(
                Fact(
                    "F-KB018-02",
                    "The field temp_c holds the air temperature in degrees Celsius measured at the return-air probe.",
                ),
            ),
        ),
        Para(
            "A reading is marked stale when the trailer has not reported for more than 20 minutes. A stale reading is still returned, but the stale field is true and the value should not be read out to a customer as the current temperature.",
            facts=(
                Fact(
                    "F-KB018-03",
                    "A reading is marked stale when the trailer has not reported for more than 20 minutes.",
                ),
            ),
        ),
        Heading(1, "Door events and alarms"),
        Para(
            "A door event has a type, either opened or closed, the time of the event and the length of the state that came before it. The list answers the question of how long a door stood open. The rules that turn an open door into an alarm are not part of this API, only the result is: an alarm item appears in the alarm list when the rule fires."
        ),
        Para(
            "An alarm item has an alarm_id, a trailer_id, a type, a state and a started_at time. The type is one of temperature_high, temperature_low, door_open and no_signal. The state is active until the alarm clears or an agent closes it."
        ),
        Para(
            "The acknowledgement path takes the alarm_id and the name of the agent and stores both with the time. An acknowledgement does not close the alarm and does not tell the customer anything. It only shows other agents that someone is working on the alarm. Acknowledging an alarm twice is allowed and keeps the first name."
        ),
        Heading(1, "Times and clocks"),
        Para(
            "All times are UTC, written in the ISO format with the letter Z at the end. Depot staff read local times on their screens, so a support agent should convert before quoting a time to a customer. The trailer clock is set by the gateway. A trailer that has been offline for days can report a time that is a few seconds off, which is why recorded_at and the server time can differ slightly."
        ),
        Heading(1, "Authentication"),
        Para(
            "Send a bearer token in the Authorization header of every request. Support agents get a read-only token from the engineering team. A token that is missing, expired or wrongly scoped is refused with status 401 or 403."
        ),
        Heading(1, "Rate limits"),
        Para(
            "Telemetry API v2 allows 300 requests per minute for each API key. A request over the limit receives status 429 and a Retry-After header that gives the wait in seconds.",
            facts=(
                Fact(
                    "F-KB018-04",
                    "Telemetry API v2 allows 300 requests per minute for each API key.",
                ),
            ),
        ),
        Heading(1, "Version lifecycle"),
        Para(
            "Telemetry API v1 is deprecated and every caller must move to v2. Telemetry API v1 will stop on 2025-09-30. After that date a v1 request is refused with status 410.",
            facts=(Fact("F-KB018-05", "Telemetry API v1 will stop on 2025-09-30."),),
        ),
        Heading(1, "Changes from version 1"),
        Bullets(
            (
                "Readings are returned newest first. Version 1 returned them oldest first.",
                "The field temperature was renamed temp_c, and the field door was renamed door_state.",
                "Alarms have their own endpoint. Version 1 mixed alarms into the reading list.",
                "Paging uses a cursor. Version 1 used page numbers, which skipped rows when new readings arrived during paging.",
            )
        ),
        Heading(1, "Errors"),
        Para(
            "Error responses carry a code and a short message in the body. The codes are explained in API Error Codes. A support agent who sees the same error twice in a row should note the request time and pass it to the engineering team, who can find the call in the gateway log."
        ),
        Heading(1, "Examples"),
        Para(
            "To check one trailer, request the readings path for its trailer_id with the parameter limit set to 1. The first item in the answer is the latest reading. If recorded_at is more than a few minutes old, check the stale field before telling the customer anything about the temperature."
        ),
        Para(
            "To see which trailers at a depot have an open alarm, request the alarms path with the parameter depot set to the depot name and the parameter state set to active. The answer lists one item per alarm with the trailer_id, the alarm type and the time it started."
        ),
    ),
)

# ---------------------------------------------------------------------------------- KB-019
KB019 = DocSpec(
    doc_id="KB-019",
    title="Telemetry API v1 Reference (deprecated)",
    fmt="md",
    acl=("support",),
    family="Telemetry API reference",
    version="1.0",
    status="superseded",
    effective_from="2023-03-06",
    owner=OWNER,
    superseded_by=("KB-018",),
    traps=("T1", "T7"),
    blocks=(
        Heading(1, "Status of this reference"),
        Para(
            "This reference describes Telemetry API v1 only. Version 1 is deprecated and its sunset date is 2025-09-30. New integrations must use version 2.",
            facts=(
                Fact(
                    "F-KB019-01",
                    "Version 1 is deprecated and its sunset date is 2025-09-30.",
                ),
            ),
        ),
        Heading(1, "Overview"),
        Para(
            "The Telemetry API gives read access to the readings that Kestrel Fleet Telemetry collects from trailer probes and door sensors. Version 1 was the first public version. It is kept running so that older dashboards and scripts do not break while their owners move to version 2. Every response is JSON and every timestamp is in UTC."
        ),
        Heading(1, "Fields"),
        Bullets(
            (
                "trailer_id identifies the trailer.",
                "depot gives the name of the depot where the trailer is based.",
                "temperature is the air temperature in degrees Celsius.",
                "door is the word open or closed.",
                "time is the time of the reading as a UTC timestamp without a time zone marker.",
            )
        ),
        Heading(1, "Endpoints"),
        Para(
            "All paths start with the base address https://telemetry.kestrel.example/v1 and use the GET method."
        ),
        Bullets(
            (
                "/trailers lists trailers with their depot and current status.",
                "/trailers/{trailer_id}/readings returns temperature readings and door state for one trailer, oldest first.",
                "/readings lists the latest reading of every trailer in one call.",
            )
        ),
        Heading(1, "Reading results"),
        Para(
            "Version 1 pages its results with the parameter page. A response returns at most 100 readings. Because the page number counts from the oldest reading, rows can be skipped or repeated when new readings arrive while a caller is paging.",
            facts=(Fact("F-KB019-02", "A response returns at most 100 readings."),),
        ),
        Para(
            "The field temperature holds the air temperature in degrees Celsius. The field door is the word open or closed. Version 1 has no stale flag, so a caller has to compare the field time with the clock itself."
        ),
        Heading(1, "Using the readings endpoint"),
        Para(
            "A caller asks for the readings of one trailer and walks through the pages from the first page. Because the oldest readings come first, a caller who wants the latest value has to walk to the last page, which costs many calls. Many older scripts do this and run into the rate limit of their key."
        ),
        Para(
            "The readings path without a trailer returns the latest reading of every trailer in one call. It is the cheapest way to fill a dashboard. Version 2 has no exact copy of this path, so a dashboard that moves to version 2 should use the trailer list together with the status field."
        ),
        Heading(1, "Authentication"),
        Para(
            "Send a bearer token in the Authorization header. Version 1 accepts the same tokens as version 2. A token that is missing or expired is refused with status 401."
        ),
        Heading(1, "Rate limits"),
        Para(
            "Telemetry API v1 allows 60 requests per minute for each API key. A request over the limit receives status 429. Version 1 does not send a Retry-After header, so callers should wait a full minute before trying again.",
            facts=(
                Fact(
                    "F-KB019-03", "Telemetry API v1 allows 60 requests per minute for each API key."
                ),
            ),
        ),
        Heading(1, "Spreading the calls"),
        Para(
            "A script that sends all its calls at the start of a minute will be refused for the rest of that minute. Callers on version 1 should spread their calls evenly. A dashboard that refreshes every trailer separately should switch to the single call that returns the latest reading of every trailer."
        ),
        Heading(1, "Moving to version 2"),
        Para(
            "Version 2 uses different field names, returns readings newest first and pages with a cursor. Support agents who still follow a bookmarked version 1 page should switch to the version 2 reference, because the limits and the field names on this page are out of date.",
            facts=(
                Fact(
                    "F-KB019-04",
                    "Version 2 uses different field names, returns readings newest first and pages with a cursor.",
                ),
            ),
        ),
        Heading(1, "Time handling and errors"),
        Para(
            "Version 1 returns time stamps without a Z at the end, although the values are in UTC. Some client libraries read such a value as local time and show the wrong hour. Version 1 also answers errors with a plain text message and the status code. It does not use the codes that are listed in API Error Codes."
        ),
        Heading(1, "Notes for support"),
        Para(
            "Customers who still use version 1 should be told about the sunset date and asked which of their systems call it. The Telemetry Platform team keeps a list of keys that still call version 1 and contacts their owners. A customer who cannot move in time should speak to the team and not wait for the date."
        ),
        Heading(1, "Known problems"),
        Para(
            "The field temperature is empty for a reading taken while the probe was recalibrating. Callers should skip such rows rather than treat them as zero. The readings endpoint is slow for trailers that have been parked for months, because it scans the whole history before it returns the first page."
        ),
    ),
)

# ---------------------------------------------------------------------------------- KB-024
KB024 = DocSpec(
    doc_id="KB-024",
    title="Release Notes 2025.3",
    fmt="txt",
    acl=("public",),
    family="Kestrel release notes",
    version="2025.3",
    status="current",
    effective_from="2025-07-14",
    owner="Release Management",
    review_due="2026-07-14",
    traps=("T3-conflict-B", "T5-neighbour-key-rotation"),
    blocks=(
        Heading(1, "Summary"),
        Para(
            "Release 2025.3 went live on 2025-07-14. It changes the Telemetry API, the Booking API, the Dock Scheduler and the gateway software that runs in the depots. Most changes are small. Read the section on the Telemetry API retirement before you plan work for the autumn."
        ),
        Heading(1, "Telemetry API v1 retirement"),
        Para(
            "Telemetry API v1 is deprecated and every caller must move to v2. Telemetry API v1 stops on 2025-12-31. After that date a v1 request is refused.",
            facts=(Fact("F-KB024-01", "Telemetry API v1 stops on 2025-12-31."),),
        ),
        Heading(1, "Telemetry API changes"),
        Para(
            "The alarm list can now be filtered by depot and by state. Alarm items carry the time the alarm started. The reading list returns a stale flag for trailers that stopped reporting. Dashboards that showed old values without a warning should use the flag."
        ),
        Heading(1, "Dashboards and the yard view"),
        Para(
            "The yard view now groups trailers by depot and can be filtered by load type. A trailer with an open alarm is drawn with a bold outline, so that it can be told apart without relying on colour. The list view can be sorted by the time since the last report, which helps when a depot wants to find the trailers that have gone quiet."
        ),
        Para(
            "The temperature chart on the trailer page now shows the setpoint as a dashed line next to the measured values. Planners asked for this because a reading that looks high is often normal for a trailer that has just been loaded and is still pulling down to its setpoint."
        ),
        Heading(1, "Booking API changes"),
        Para(
            "The Booking API now accepts a priority flag on new bookings. A booking with the flag set is shown at the top of the planner queue in the depot. The flag does not change the slot the dock gives to the truck.",
            facts=(
                Fact("F-KB024-02", "The Booking API now accepts a priority flag on new bookings."),
            ),
        ),
        Para(
            "Cancelling a booking through the API now returns the cancelled booking in the response body. Earlier releases returned an empty body, which made it hard for client tools to confirm what was cancelled."
        ),
        Heading(1, "Dock Scheduler changes"),
        Para(
            "The Dock Scheduler now shows the carrier name beside every booked slot. Planners asked for this because several carriers use similar trailer numbers. The slot colour still shows the load type.",
            facts=(
                Fact(
                    "F-KB024-03",
                    "The Dock Scheduler now shows the carrier name beside every booked slot.",
                ),
            ),
        ),
        Para(
            "The day view loads faster for depots with many docks. The week view is unchanged. Printing a day view now fits on one sheet in landscape layout."
        ),
        Heading(1, "Partner console"),
        Para(
            "The partner console has a new button that sends a test event to a webhook endpoint. The test event is signed in the same way as a real event. The list of recent deliveries now shows the time the receiver took to answer, which makes slow receivers easier to find."
        ),
        Para(
            "The client list shows the date a client secret was last replaced. Account owners asked for this so that they could see at a glance which clients had old secrets."
        ),
        Heading(1, "Driver messages"),
        Para(
            "Drivers who have opted in now receive a text message when the dock is ready for their truck. The message contains the depot name, the dock number and the booking reference. Drivers who have not opted in see no change. The opt-in is set by the carrier in the Booking API or by the depot desk on request."
        ),
        Heading(1, "Gateway software"),
        Para(
            "Gateway software 4.2 adds a local buffer that holds readings while a trailer is out of coverage. When the trailer reconnects, the buffered readings are sent in order and keep their original recording times. Before this release a gap in coverage left a gap in the chart.",
            facts=(
                Fact(
                    "F-KB024-04",
                    "Gateway software 4.2 adds a local buffer that holds readings while a trailer is out of coverage.",
                ),
            ),
        ),
        Para(
            "Gateway keys are renewed as part of routine key rotation. Customers and depot staff do not need to take any action for this release."
        ),
        Heading(1, "Maintenance for this release"),
        Para(
            "The Booking API was unavailable for about twenty minutes on the night of 2025-07-13 while the new version was started. Callers received code E5003 during that time, as described in API Error Codes. The Telemetry API stayed available throughout. The Dock Scheduler was switched to read-only mode for the same period, so planners could look at the day view but not change it."
        ),
        Heading(1, "Documentation"),
        Para(
            "The reference pages for the Telemetry API and the Booking API were reorganised so that each path has its own entry. The page with error codes now groups the codes by the first digit. Examples were added for paging through readings with a cursor."
        ),
        Heading(1, "Fixes"),
        Bullets(
            (
                "A door event that arrived twice after a reconnect is now stored once.",
                "Alarm acknowledgements made from a phone browser are saved correctly.",
                "The trailer list no longer shows a trailer in two depots after a transfer.",
                "Time stamps on exported readings now end with the letter Z so that spreadsheets read them as UTC.",
            )
        ),
        Heading(1, "Known issues"),
        Para(
            "The export of a very long reading history can time out in the browser. Split the export into months until the next release. The depot map does not yet show trailers that are in transit between depots."
        ),
        Heading(1, "Upgrade notes"),
        Para(
            "Depots receive the gateway update overnight, one depot at a time. Depot staff do not need to restart anything. If a gateway has not updated by the next morning, report it to the engineering team through the usual support channel and keep using the old software until it is fixed."
        ),
        Para(
            "Client developers should read the notes for the Telemetry API and the Booking API before the next planning meeting. Support agents should know that the stale flag is new, and that customers may ask why a trailer shows a warning instead of a temperature."
        ),
    ),
)

DOCS: list[DocSpec] = [KB018, KB019, KB024]
