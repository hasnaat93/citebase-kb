Kestrel Cold Logistics is an invented company. Synthetic data.
---
Doc ID: KB-021
Title: Webhook Delivery and Retry Notes
Family: Webhook delivery notes
Version: 1.4
Status: current
Effective from: 2025-05-12
Effective to: 
Owner: Integration Platform team
Review due: 2026-05-31
Supersedes: 
Superseded by: 
Access groups: engineering
---

# Webhook Delivery and Retry Notes

## 1 Purpose

Kestrel Fleet Telemetry and the Booking API can push events to a customer endpoint instead of waiting for the customer to ask. These notes describe what the sender does, what a receiver must do, and how failed deliveries are handled. They are written for engineers who support customer integrations.

## 2 Events

- alarm.opened is sent when a trailer raises a new alarm.
- alarm.closed is sent when the alarm clears or an agent closes it.
- booking.confirmed is sent when a planner confirms a booking.
- booking.cancelled is sent when a booking is cancelled by anyone.

## 3 Configuring an endpoint

A customer registers an endpoint address in the partner console and chooses the events it wants. The address must use HTTPS and must be reachable from the internet. An address that points into a private range is refused when the endpoint is saved. The console shows the shared secret once, in the same way as a client secret.

## 4 Delivery format

Each delivery is an HTTPS POST with a JSON body. The body holds the event name, the time the event happened and the data of the object that changed. Every webhook carries an event_id that stays the same across redeliveries. The receiver can recognise an event it has already handled with it.

## 5 Order and size

Events for one object are sent in the order they happened, but the order across different objects is not promised. A receiver that needs a strict order should compare the occurred_at time in the body and not the time of arrival. After a failed delivery is repeated, an older event can arrive after a newer one.

A body is at most 64 KB. A booking event carries the booking_id, the state and the fields that changed. An alarm event carries the trailer_id, the alarm type and the time. It does not carry readings, and the receiver asks the Telemetry API for those.

## 6 Checking the signature

The header X-Kestrel-Signature holds an HMAC of the raw request body, made with the shared secret of the endpoint. The receiver must compute the same HMAC over the bytes it received, before any JSON parsing, and refuse the request when the two values differ. A receiver that parses first and signs the re-encoded JSON will see mismatches whenever the sender and receiver order fields differently.

## 7 What counts as success

A delivery counts as successful only when the receiver answers with a status in the 200 range within 10 seconds. A redirect, a client error, a server error or a slow answer all count as a failed delivery. A receiver that needs more time should accept the event, answer at once and do the work afterwards.

## 8 Retry behaviour

The sender repeats a failed delivery with a wait that grows after each failure. The repeats stop when the delivery succeeds or when the event has been waiting for longer than its delivery window. The window is the same for every endpoint. Engineers should not promise a customer an exact time of redelivery, because the wait includes a small random part that spreads the load.

The sender repeats a failed delivery at most 8 times. After the last repeat has failed, the sender does not try that event again by itself. The customer can ask for the event to be sent again from the partner console once the receiver works.

## 9 Receivers and duplicates

Because a delivery can be repeated, a receiver must treat the event_id as a key and ignore an event it has already stored. A receiver that sends an email or books a truck on every delivery will do it twice after a timeout. Customers who report duplicate emails from their own system nearly always have a receiver without this check.

## 10 Failed deliveries and paused endpoints

An endpoint that keeps failing is paused and shown as suspended in the partner console. Events for a suspended endpoint are kept for a short time, and the customer can ask for them to be sent again once the receiver works. Support agents cannot unpause an endpoint. The request goes to the Integration Platform team.

## 11 Typical customer problems

- Signature mismatch: the receiver signed parsed JSON and not the raw body.
- Duplicate emails: the receiver does not store the event_id.
- Endpoint suspended: the receiver answered with an error for a long time, often during a release of the customer's own system.
- Missing events: the endpoint was not subscribed to the event name, or the event happened while the endpoint was suspended.

## 12 Secrets

The shared secret of an endpoint is replaced in the partner console. The old secret keeps working for a short overlap so that a receiver can be changed without a gap. Receivers should not write the secret or the full signature header to their logs.

## 13 Monitoring on our side

The Integration Platform team watches the share of failed deliveries for each endpoint and for the sender as a whole. A rise in failures for many endpoints at once points to a problem on the Kestrel side and not to the receivers.

## 14 Checking a delivery

The partner console lists recent deliveries per endpoint with the status the receiver returned and the time it took. Engineers can compare this with the gateway log by event_id. The error codes shown for failed deliveries are explained in API Error Codes.

## 15 Testing an endpoint

A customer can send a test event from the console. The test event has the name test.ping and a fixed body. It is signed in the same way as a real event, so it is a good way to check the signature code before the first real alarm arrives.

Archive ref: qk64e04f957f. This document is reviewed on the date shown in the control block.
