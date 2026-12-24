"""KB-020 Booking API Guide, KB-021 Webhook Delivery and Retry Notes, KB-022 API Error Codes and
KB-023 Authentication and Token Scopes.

Traps: look-alike L4 (KB-020 names KB-018 and states its own limit of 120 requests per minute),
and reserved sections where a held-out paragraph is appended later (plan 3.4):
  KB-020 "Late arrivals and changes"  (dock late-arrival grace window, pair with KB-005)
  KB-021 "Retry behaviour"            (webhook retry count, pair with KB-022)
  KB-022 "Retryable codes"            (webhook retry count, pair with KB-021)
These sections state no number about the held-out topic.
"""

from __future__ import annotations

from corpus.spec import Bullets, DocSpec, Fact, Heading, Para

# ---------------------------------------------------------------------------------- KB-020
KB020 = DocSpec(
    doc_id="KB-020",
    title="Booking API Guide",
    fmt="md",
    acl=("support",),
    family="Booking API guide",
    version="3.1",
    status="current",
    effective_from="2025-04-22",
    owner="Customer Integration team",
    review_due="2026-04-30",
    traps=("T3-lookalike-L4", "heldout-slot"),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "The Booking API lets a carrier or a customer system reserve a dock slot at a Kestrel depot without phoning the depot desk. This guide is for support agents who answer questions from the people who build or run those client systems. It explains what a booking is, how it changes state, and what to say when a request is refused."
        ),
        Heading(1, "What a booking is"),
        Para(
            "A booking holds one dock slot for one truck and one load type. It has a booking_id, a depot, a carrier name, a planned arrival time and a pallet count. The Dock Scheduler shows every booking as a block on the day view of its depot.",
            facts=(
                Fact(
                    "F-KB020-01", "A booking holds one dock slot for one truck and one load type."
                ),
            ),
        ),
        Heading(1, "Reading a booking"),
        Bullets(
            (
                "booking_id identifies the booking and is the value to ask a customer for.",
                "depot, carrier and load_type say where, who and what.",
                "planned_arrival is the time that the carrier asked for.",
                "slot_start is the start of the slot that the planner confirmed, which can differ from the request.",
                "pallets is the pallet count that the carrier gave.",
            )
        ),
        Para(
            "Customers sometimes ask why the API shows a different arrival time than their own plan. The API keeps the time the carrier sent in planned_arrival, and the planner may move the slot. The time of the confirmed slot is in slot_start."
        ),
        Heading(1, "Dock and load types"),
        Para(
            "Kestrel depots have three kinds of dock: chilled, frozen and ambient. A booking names one load type, and the planner matches it to a dock of the same kind. A load type that the depot cannot handle is refused when the planner looks at the request."
        ),
        Heading(1, "Booking states"),
        Bullets(
            (
                "requested: the carrier has asked for a slot and the planner has not looked at it yet.",
                "confirmed: the planner has accepted the slot and the dock is held.",
                "checked_in: the truck has been registered at the gate.",
                "completed: the truck has left the dock.",
                "cancelled: the booking was withdrawn and the slot is free again.",
            )
        ),
        Heading(1, "Creating a booking"),
        Para(
            "A client sends the depot, the carrier name, the planned arrival time, the load type and the pallet count. If the slot is free, the API answers with the new booking in the state requested. A booking request for a slot that is already taken is refused with code E2101. The answer lists the next free slots at the same depot.",
            facts=(
                Fact(
                    "F-KB020-02",
                    "A booking request for a slot that is already taken is refused with code E2101.",
                ),
            ),
        ),
        Para(
            "Pallet counts above what the dock can lift in one slot are refused with code E2102. Customers who ship oversized loads should phone the depot desk, because the planner may split the load over two slots."
        ),
        Heading(1, "Checking in at the gate"),
        Para(
            "When a truck arrives, the gate clerk finds the booking by booking_id or by the truck registration and marks it checked_in. The API shows the change of state within seconds, so a customer system can tell its driver that the truck has been registered."
        ),
        Heading(1, "Late arrivals and changes"),
        Para(
            "A carrier whose truck will arrive late should change the planned arrival time through the API or phone the depot desk. The planner decides whether the slot can be kept or must be given to the next truck. A change made through the API shows up on the day view straight away."
        ),
        Heading(1, "Cancelling a booking"),
        Para(
            "A booking in the state confirmed can be cancelled by the carrier until the truck is checked in at the gate. After check-in, only the depot planner can cancel it. A cancelled booking cannot be reopened. The carrier must create a new one.",
            facts=(
                Fact(
                    "F-KB020-03",
                    "A booking in the state confirmed can be cancelled by the carrier until the truck is checked in at the gate.",
                ),
            ),
        ),
        Heading(1, "Rate limits and the Telemetry API"),
        Para(
            "The Booking API has its own limit of 120 requests per minute for each API key, separate from the Telemetry API v2 limit stated in KB-018. A client that uses both APIs has two separate budgets.",
            facts=(
                Fact(
                    "F-KB020-04",
                    "The Booking API has its own limit of 120 requests per minute for each API key, separate from the Telemetry API v2 limit stated in KB-018.",
                ),
            ),
        ),
        Heading(1, "Access and scopes"),
        Para(
            "Clients use the same tokens as for the other Kestrel APIs. The scope bookings:write is needed to create, change or cancel a booking, and bookings:read is enough to look at one. Support agents have read access only, so they cannot change a booking through the API."
        ),
        Heading(1, "The Dock Scheduler"),
        Para(
            "The Dock Scheduler is the planner's view of the same bookings. A change made in the scheduler shows up in the API, and a change made through the API shows up in the scheduler. Support agents cannot change a booking in the scheduler, but they can see every booking of a depot."
        ),
        Heading(1, "Questions from customers"),
        Para(
            "Customers often ask why a booking they made last night is not on the day view. Check the booking state first. A booking in the state requested does not hold a dock until the planner confirms it. Ask the customer for the booking_id and look the booking up before you promise a slot."
        ),
        Para(
            "Some customers want to book for a depot that does not handle their load type, for example a frozen load at a depot that only has chilled docks. The API accepts the request, but the planner will refuse it. Tell the customer early, and suggest the nearest depot that has a matching dock."
        ),
        Heading(1, "Contacts"),
        Para(
            "Questions about the Booking API that this guide does not answer go to the Customer Integration team. Problems with a single booking go to the planner of the depot that holds it."
        ),
    ),
)

# ---------------------------------------------------------------------------------- KB-021
KB021 = DocSpec(
    doc_id="KB-021",
    title="Webhook Delivery and Retry Notes",
    fmt="md",
    acl=("engineering",),
    family="Webhook delivery notes",
    version="1.4",
    status="current",
    effective_from="2025-05-12",
    owner="Integration Platform team",
    review_due="2026-05-31",
    traps=("heldout-webhook",),
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "Kestrel Fleet Telemetry and the Booking API can push events to a customer endpoint instead of waiting for the customer to ask. These notes describe what the sender does, what a receiver must do, and how failed deliveries are handled. They are written for engineers who support customer integrations."
        ),
        Heading(1, "Events"),
        Bullets(
            (
                "alarm.opened is sent when a trailer raises a new alarm.",
                "alarm.closed is sent when the alarm clears or an agent closes it.",
                "booking.confirmed is sent when a planner confirms a booking.",
                "booking.cancelled is sent when a booking is cancelled by anyone.",
            )
        ),
        Heading(1, "Configuring an endpoint"),
        Para(
            "A customer registers an endpoint address in the partner console and chooses the events it wants. The address must use HTTPS and must be reachable from the internet. An address that points into a private range is refused when the endpoint is saved. The console shows the shared secret once, in the same way as a client secret."
        ),
        Heading(1, "Delivery format"),
        Para(
            "Each delivery is an HTTPS POST with a JSON body. The body holds the event name, the time the event happened and the data of the object that changed. Every webhook carries an event_id that stays the same across redeliveries. The receiver can recognise an event it has already handled with it.",
            facts=(
                Fact(
                    "F-KB021-01",
                    "Every webhook carries an event_id that stays the same across redeliveries.",
                ),
            ),
        ),
        Heading(1, "Order and size"),
        Para(
            "Events for one object are sent in the order they happened, but the order across different objects is not promised. A receiver that needs a strict order should compare the occurred_at time in the body and not the time of arrival. After a failed delivery is repeated, an older event can arrive after a newer one."
        ),
        Para(
            "A body is at most 64 KB. A booking event carries the booking_id, the state and the fields that changed. An alarm event carries the trailer_id, the alarm type and the time. It does not carry readings, and the receiver asks the Telemetry API for those."
        ),
        Heading(1, "Checking the signature"),
        Para(
            "The header X-Kestrel-Signature holds an HMAC of the raw request body, made with the shared secret of the endpoint. The receiver must compute the same HMAC over the bytes it received, before any JSON parsing, and refuse the request when the two values differ. A receiver that parses first and signs the re-encoded JSON will see mismatches whenever the sender and receiver order fields differently.",
            facts=(
                Fact(
                    "F-KB021-02",
                    "The header X-Kestrel-Signature holds an HMAC of the raw request body, made with the shared secret of the endpoint.",
                ),
            ),
        ),
        Heading(1, "What counts as success"),
        Para(
            "A delivery counts as successful only when the receiver answers with a status in the 200 range within 10 seconds. A redirect, a client error, a server error or a slow answer all count as a failed delivery. A receiver that needs more time should accept the event, answer at once and do the work afterwards.",
            facts=(
                Fact(
                    "F-KB021-03",
                    "A delivery counts as successful only when the receiver answers with a status in the 200 range within 10 seconds.",
                ),
            ),
        ),
        Heading(1, "Retry behaviour"),
        Para(
            "The sender repeats a failed delivery with a wait that grows after each failure. The repeats stop when the delivery succeeds or when the event has been waiting for longer than its delivery window. The window is the same for every endpoint. Engineers should not promise a customer an exact time of redelivery, because the wait includes a small random part that spreads the load."
        ),
        Heading(1, "Receivers and duplicates"),
        Para(
            "Because a delivery can be repeated, a receiver must treat the event_id as a key and ignore an event it has already stored. A receiver that sends an email or books a truck on every delivery will do it twice after a timeout. Customers who report duplicate emails from their own system nearly always have a receiver without this check."
        ),
        Heading(1, "Failed deliveries and paused endpoints"),
        Para(
            "An endpoint that keeps failing is paused and shown as suspended in the partner console. Events for a suspended endpoint are kept for a short time, and the customer can ask for them to be sent again once the receiver works. Support agents cannot unpause an endpoint. The request goes to the Integration Platform team.",
            facts=(
                Fact(
                    "F-KB021-04",
                    "An endpoint that keeps failing is paused and shown as suspended in the partner console.",
                ),
            ),
        ),
        Heading(1, "Typical customer problems"),
        Bullets(
            (
                "Signature mismatch: the receiver signed parsed JSON and not the raw body.",
                "Duplicate emails: the receiver does not store the event_id.",
                "Endpoint suspended: the receiver answered with an error for a long time, often during a release of the customer's own system.",
                "Missing events: the endpoint was not subscribed to the event name, or the event happened while the endpoint was suspended.",
            )
        ),
        Heading(1, "Secrets"),
        Para(
            "The shared secret of an endpoint is replaced in the partner console. The old secret keeps working for a short overlap so that a receiver can be changed without a gap. Receivers should not write the secret or the full signature header to their logs."
        ),
        Heading(1, "Monitoring on our side"),
        Para(
            "The Integration Platform team watches the share of failed deliveries for each endpoint and for the sender as a whole. A rise in failures for many endpoints at once points to a problem on the Kestrel side and not to the receivers."
        ),
        Heading(1, "Checking a delivery"),
        Para(
            "The partner console lists recent deliveries per endpoint with the status the receiver returned and the time it took. Engineers can compare this with the gateway log by event_id. The error codes shown for failed deliveries are explained in API Error Codes."
        ),
        Heading(1, "Testing an endpoint"),
        Para(
            "A customer can send a test event from the console. The test event has the name test.ping and a fixed body. It is signed in the same way as a real event, so it is a good way to check the signature code before the first real alarm arrives."
        ),
    ),
)

# ---------------------------------------------------------------------------------- KB-022
KB022 = DocSpec(
    doc_id="KB-022",
    title="API Error Codes",
    fmt="txt",
    acl=("public",),
    family="API error codes",
    version="2.2",
    status="current",
    effective_from="2025-03-10",
    owner="Customer Integration team",
    review_due="2026-03-31",
    traps=("heldout-webhook",),
    blocks=(
        Heading(1, "How to read an error"),
        Para(
            "Every error response from the Kestrel APIs has two parts, a code and a message. The code starts with the letter E and four digits. The message is for people and can change in wording. Programs should look at the code only. The first digit of the code tells you where the problem is."
        ),
        Para(
            "Codes that start with E1 are about the token. Codes that start with E2 are about the content of the request. Codes that start with E3 are about limits and delivery. Codes that start with E5 are problems on the Kestrel side.",
            facts=(
                Fact(
                    "F-KB022-01",
                    "Codes that start with E1 are about the token.",
                ),
            ),
        ),
        Heading(1, "Parts of an error answer"),
        Para(
            "A typical error answer has the fields code, message and request_id. The request_id is a short string that identifies the call in the gateway log. Customers should quote it when they contact the team, because it lets an engineer find the call without searching by time."
        ),
        Heading(1, "Token codes"),
        Bullets(
            (
                "E1001: no token was sent. Add the Authorization header and try again.",
                "E1002: the token has expired. Ask for a new token and send the request again.",
                "E1003: the token is valid but does not have the scope this path needs. Ask the account owner for a wider scope.",
            ),
        ),
        Para(
            "E1002 and E1003 are often confused. E1002 is about time: the token was good once and is not any more. E1003 is about permission: the token is good now but is not wide enough. The fix is different in each case, so read the code and not only the HTTP status."
        ),
        Heading(1, "Request codes"),
        Bullets(
            (
                "E2001: the body is not valid JSON or a required field is missing.",
                "E2002: the trailer_id does not match any trailer that the key can see.",
                "E2003: the booking_id does not match any booking that the key can see.",
                "E2101: the dock slot that was asked for is already taken. The answer lists the next free slots at the same depot.",
                "E2102: the pallet count is more than the dock can lift in one slot.",
            )
        ),
        Para(
            "A code E2002 or E2003 is also returned when the object exists but the key may not see it. The answer is the same in both cases on purpose, so a caller cannot learn which objects exist.",
            facts=(
                Fact(
                    "F-KB022-02",
                    "A code E2002 or E2003 is also returned when the object exists but the key may not see it.",
                ),
            ),
        ),
        Heading(1, "Limit codes"),
        Bullets(
            (
                "E3001: too many requests. The HTTP status is 429. Wait for the time in the Retry-After header, or one full minute if the header is missing.",
                "E3002: the endpoint that should receive a webhook could not be reached.",
                "E3003: the endpoint answered with an error status or took too long to answer.",
                "E3004: the endpoint is suspended because earlier deliveries failed.",
            )
        ),
        Heading(1, "Webhook codes"),
        Para(
            "Codes E3002, E3003 and E3004 appear in the partner console next to a failed webhook delivery. They tell the customer which part of the delivery went wrong: the address could not be reached, the receiver answered badly or too slowly, or the endpoint has been paused. The console shows the status the receiver returned, which is usually enough to find the cause."
        ),
        Heading(1, "Retryable codes"),
        Para(
            "Some errors are worth trying again and some are not. A call that failed with a code in the E1 or E2 range will fail in the same way if it is repeated unchanged, so fix the call first. A call that failed with E3001 or a code in the E5 range may work later. Repeat such a call after a short wait, and make the wait longer each time."
        ),
        Heading(1, "Server codes"),
        Bullets(
            (
                "E5001: Kestrel had an internal problem. The request was not processed.",
                "E5002: a service behind the API did not answer in time. The request may or may not have been processed. Check before sending a booking again.",
                "E5003: the API is down for planned maintenance. The message names the end time.",
            )
        ),
        Heading(1, "Handling errors in client code"),
        Para(
            "Client code should keep a list of the codes it knows and treat any other code by its first digit. An unknown code that starts with E2 is a problem with the request, and the client should log it and stop. An unknown code that starts with E5 is a problem on the Kestrel side, and the client can wait and try later."
        ),
        Para(
            "New codes are added at the end of their group, and a code is never reused for a different problem. A code that is no longer sent is marked as retired and stays on this page. The Telemetry API v1 does not use these codes and answers with plain text messages."
        ),
        Heading(1, "HTTP status and code"),
        Para(
            "The HTTP status gives the same hint in a coarser form. Status 401 goes with E1001 and E1002. Status 403 goes with E1003. Status 400 and 404 go with the E2 codes. Status 429 goes with E3001. Status 500, 502 and 503 go with the E5 codes."
        ),
        Heading(1, "When to contact the team"),
        Para(
            "Customers should contact the Customer Integration team when an E5 code keeps coming back for more than an hour, or when a code appears that is not on this page. Give the team the code, the time of the request in UTC and the booking_id or trailer_id that was involved. Do not send tokens or secrets in the message.",
            facts=(
                Fact(
                    "F-KB022-03",
                    "Give the team the code, the time of the request in UTC and the booking_id or trailer_id that was involved.",
                ),
            ),
        ),
    ),
)

# ---------------------------------------------------------------------------------- KB-023
KB023 = DocSpec(
    doc_id="KB-023",
    title="Authentication and Token Scopes",
    fmt="docx",
    acl=("engineering",),
    family="API authentication",
    version="2.1",
    status="current",
    effective_from="2025-03-24",
    owner="Platform Security team",
    review_due="2026-03-31",
    blocks=(
        Heading(1, "Purpose"),
        Para(
            "This document explains how a client gets a token for the Kestrel APIs, how long the token works, and which scope a client needs for each job. It is for engineers who set up integrations and who answer questions about refused requests."
        ),
        Heading(1, "Getting a token"),
        Para(
            "A client registers once in the partner console and receives a client id and a client secret. The client secret is shown once when the client is created. After that it cannot be displayed again, only replaced. The client sends the id and the secret to the token endpoint and gets an access token and a refresh token in return.",
            facts=(
                Fact("F-KB023-01", "The client secret is shown once when the client is created."),
            ),
        ),
        Heading(1, "Which grant to use"),
        Para(
            "Server to server clients use the client credentials grant. Tools that act for a person use the authorization code grant, in which the person signs in and agrees to the scopes. A customer system that has no person at the keyboard should never use the second kind, because the person's session ends and the system stops working."
        ),
        Heading(1, "Token format and use"),
        Para(
            "Tokens are opaque strings. Clients must not read them or rely on their length or content, because the format can change. Only the token endpoint and the API gateway can tell whether a token is valid. The token goes in the Authorization header after the word Bearer. A token in a URL is refused, because URLs end up in logs."
        ),
        Heading(1, "Token lifetime"),
        Para(
            "Access tokens last 30 minutes and cannot be extended. A client that holds a token for longer than half an hour must ask for a new one, either with its refresh token or with its id and secret. A request with an old token is refused with code E1002.",
            facts=(Fact("F-KB023-02", "Access tokens last 30 minutes and cannot be extended."),),
        ),
        Para(
            "Refresh tokens last 14 days and can be used once. Each use returns a new refresh token, and the old one stops working at once. A client that stores the refresh token must write the new value before it uses the new access token, or a crash in between leaves the client without a valid token.",
            facts=(Fact("F-KB023-03", "Refresh tokens last 14 days and can be used once."),),
        ),
        Heading(1, "Scopes"),
        Para(
            "A token carries one or more scopes. A request to a path that needs a scope the token does not have is refused with code E1003."
        ),
        Bullets(
            (
                "telemetry:read allows the reading and door event paths of the Telemetry API.",
                "telemetry:alarms allows the alarm list and the acknowledgement path.",
                "bookings:read allows the booking list and the booking detail paths.",
                "bookings:write allows creating, changing and cancelling bookings.",
                "webhooks:manage allows creating, changing and deleting webhook endpoints.",
            )
        ),
        Para(
            "The scope webhooks:manage is needed to create or delete a webhook endpoint. It is not included in any other scope, and it is not given to support agents.",
            facts=(
                Fact(
                    "F-KB023-04",
                    "The scope webhooks:manage is needed to create or delete a webhook endpoint.",
                ),
            ),
        ),
        Para(
            "A client whose own clock is wrong may think that a fresh token has expired. The server decides the expiry, and the response carries the remaining lifetime in seconds. Clients should use that value and not their own clock."
        ),
        Heading(1, "Scopes for support staff"),
        Para(
            "Support agents receive telemetry:read and bookings:read only. A support agent who needs to acknowledge alarms asks the engineering team for telemetry:alarms, which is given for a named person and removed when the need ends."
        ),
        Heading(1, "Service accounts"),
        Para(
            "Customer systems should use a service account and not the login of a person. A service account has a name, an owner in the customer's organisation and a fixed list of scopes. Kestrel staff who build internal tools follow the same rule. A tool that needs to read and write should have two service accounts, so that the read-only part can never write."
        ),
        Heading(1, "Replacing and withdrawing access"),
        Para(
            "A client secret can be replaced from the partner console. The old secret stops working when the new one is confirmed, so a customer should change the value in its own system first and confirm in the console second. When a customer leaves, the account owner withdraws the client, and every token issued to it stops working on its next use."
        ),
        Heading(1, "Logging"),
        Para(
            "The gateway logs the client id, the scope, the path and the result of every call. It does not log tokens or secrets. An engineer who investigates a problem asks the customer for the time of the call and the client id."
        ),
        Heading(1, "Speaking to customers"),
        Para(
            "An engineer who answers a customer should name the code the customer received, say what it means and say what to change. Tokens and secrets are never sent by email or chat. If a customer has pasted a secret into a ticket, the customer should replace it in the console and the message should be removed."
        ),
        Heading(1, "Common problems"),
        Bullets(
            (
                "A client gets E1002 after about half an hour: it is not asking for a new token in time.",
                "A client gets E1003 on a path that worked last week: its scope list was narrowed.",
                "A client gets E1001 only from one server: that server sends the header under a different name or drops it in a proxy.",
                "A client that was withdrawn still shows traffic in the log: the traffic is refused requests, and each one has a code.",
            )
        ),
    ),
)

DOCS: list[DocSpec] = [KB020, KB021, KB022, KB023]
