Kestrel Cold Logistics is an invented company. Synthetic data.
---
Doc ID: KB-018
Title: Telemetry API v2 Reference
Family: Telemetry API reference
Version: 2.0
Status: current
Effective from: 2025-02-03
Effective to: 
Owner: Telemetry Platform team
Review due: 2026-08-31
Supersedes: KB-019
Superseded by: 
Access groups: support
---

# Telemetry API v2 Reference

## 1 Overview

The Telemetry API gives read access to the readings that Kestrel Fleet Telemetry collects from trailer probes and door sensors. Version 2 is the current version. Support agents use it to look up the last known state of a trailer while a customer is on the phone, and the depot dashboards use it to show the whole yard at once. Every response is JSON and every timestamp is in UTC.

This reference replaces the version 1 reference. Field names that changed between the two versions are listed near the end of this page.

## 2 Endpoints

All paths start with the base address https://telemetry.kestrel.example/v2 and use the GET method unless stated.

- /trailers lists trailers with their depot and current status.
- /trailers/{trailer_id}/readings returns temperature readings for one trailer, newest first.
- /trailers/{trailer_id}/door-events returns the door open and door close events for one trailer.
- /alarms lists the active and recent alarms for every trailer that the API key can see.
- /alarms/{alarm_id}/ack uses the POST method and records that an agent has acknowledged an alarm.

## 3 Query parameters

- depot limits the trailer list or the alarm list to one depot, written as the depot name.
- state limits the alarm list to active alarms or to closed alarms.
- from and to limit readings or door events to a time range, written as UTC timestamps.
- limit sets how many readings come back in one response, up to the maximum described below.
- cursor continues a list from the point where the previous response ended.

## 4 Reading results

A reading request returns at most 500 readings in one response. When more readings exist, the response carries a next_cursor value. Pass it back as the cursor parameter to get the next page. Do not build the cursor yourself, because its format can change without notice.

The field temp_c holds the air temperature in degrees Celsius measured at the return-air probe. The field setpoint_c holds the temperature the reefer unit is trying to reach. The field door_state is either open or closed, and recorded_at is the time the trailer made the measurement, not the time the server received it.

A reading is marked stale when the trailer has not reported for more than 20 minutes. A stale reading is still returned, but the stale field is true and the value should not be read out to a customer as the current temperature.

## 5 Door events and alarms

A door event has a type, either opened or closed, the time of the event and the length of the state that came before it. The list answers the question of how long a door stood open. The rules that turn an open door into an alarm are not part of this API, only the result is: an alarm item appears in the alarm list when the rule fires.

An alarm item has an alarm_id, a trailer_id, a type, a state and a started_at time. The type is one of temperature_high, temperature_low, door_open and no_signal. The state is active until the alarm clears or an agent closes it.

The acknowledgement path takes the alarm_id and the name of the agent and stores both with the time. An acknowledgement does not close the alarm and does not tell the customer anything. It only shows other agents that someone is working on the alarm. Acknowledging an alarm twice is allowed and keeps the first name.

## 6 Times and clocks

All times are UTC, written in the ISO format with the letter Z at the end. Depot staff read local times on their screens, so a support agent should convert before quoting a time to a customer. The trailer clock is set by the gateway. A trailer that has been offline for days can report a time that is a few seconds off, which is why recorded_at and the server time can differ slightly.

## 7 Authentication

Send a bearer token in the Authorization header of every request. Support agents get a read-only token from the engineering team. A token that is missing, expired or wrongly scoped is refused with status 401 or 403.

## 8 Rate limits

Telemetry API v2 allows 300 requests per minute for each API key. A request over the limit receives status 429 and a Retry-After header that gives the wait in seconds.

## 9 Version lifecycle

Telemetry API v1 is deprecated and every caller must move to v2. Telemetry API v1 will stop on 2025-09-30. After that date a v1 request is refused with status 410.

## 10 Changes from version 1

- Readings are returned newest first. Version 1 returned them oldest first.
- The field temperature was renamed temp_c, and the field door was renamed door_state.
- Alarms have their own endpoint. Version 1 mixed alarms into the reading list.
- Paging uses a cursor. Version 1 used page numbers, which skipped rows when new readings arrived during paging.

## 11 Errors

Error responses carry a code and a short message in the body. The codes are explained in API Error Codes. A support agent who sees the same error twice in a row should note the request time and pass it to the engineering team, who can find the call in the gateway log.

## 12 Examples

To check one trailer, request the readings path for its trailer_id with the parameter limit set to 1. The first item in the answer is the latest reading. If recorded_at is more than a few minutes old, check the stale field before telling the customer anything about the temperature.

To see which trailers at a depot have an open alarm, request the alarms path with the parameter depot set to the depot name and the parameter state set to active. The answer lists one item per alarm with the trailer_id, the alarm type and the time it started.

Archive ref: qk4358a18c12. Check the document library for the current version before acting on this page.
