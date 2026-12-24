Kestrel Cold Logistics is an invented company. Synthetic data.
---
Doc ID: KB-019
Title: Telemetry API v1 Reference (deprecated)
Family: Telemetry API reference
Version: 1.0
Status: superseded
Effective from: 2023-03-06
Effective to: 
Owner: Telemetry Platform team
Review due: 
Supersedes: 
Superseded by: KB-018
Access groups: support
---

# Telemetry API v1 Reference (deprecated)

## 1 Status of this reference

This reference describes Telemetry API v1 only. Version 1 is deprecated and its sunset date is 2025-09-30. New integrations must use version 2.

## 2 Overview

The Telemetry API gives read access to the readings that Kestrel Fleet Telemetry collects from trailer probes and door sensors. Version 1 was the first public version. It is kept running so that older dashboards and scripts do not break while their owners move to version 2. Every response is JSON and every timestamp is in UTC.

## 3 Fields

- trailer_id identifies the trailer.
- depot gives the name of the depot where the trailer is based.
- temperature is the air temperature in degrees Celsius.
- door is the word open or closed.
- time is the time of the reading as a UTC timestamp without a time zone marker.

## 4 Endpoints

All paths start with the base address https://telemetry.kestrel.example/v1 and use the GET method.

- /trailers lists trailers with their depot and current status.
- /trailers/{trailer_id}/readings returns temperature readings and door state for one trailer, oldest first.
- /readings lists the latest reading of every trailer in one call.

## 5 Reading results

Version 1 pages its results with the parameter page. A response returns at most 100 readings. Because the page number counts from the oldest reading, rows can be skipped or repeated when new readings arrive while a caller is paging.

The field temperature holds the air temperature in degrees Celsius. The field door is the word open or closed. Version 1 has no stale flag, so a caller has to compare the field time with the clock itself.

## 6 Using the readings endpoint

A caller asks for the readings of one trailer and walks through the pages from the first page. Because the oldest readings come first, a caller who wants the latest value has to walk to the last page, which costs many calls. Many older scripts do this and run into the rate limit of their key.

The readings path without a trailer returns the latest reading of every trailer in one call. It is the cheapest way to fill a dashboard. Version 2 has no exact copy of this path, so a dashboard that moves to version 2 should use the trailer list together with the status field.

## 7 Authentication

Send a bearer token in the Authorization header. Version 1 accepts the same tokens as version 2. A token that is missing or expired is refused with status 401.

## 8 Rate limits

Telemetry API v1 allows 60 requests per minute for each API key. A request over the limit receives status 429. Version 1 does not send a Retry-After header, so callers should wait a full minute before trying again.

## 9 Spreading the calls

A script that sends all its calls at the start of a minute will be refused for the rest of that minute. Callers on version 1 should spread their calls evenly. A dashboard that refreshes every trailer separately should switch to the single call that returns the latest reading of every trailer.

## 10 Moving to version 2

Version 2 uses different field names, returns readings newest first and pages with a cursor. Support agents who still follow a bookmarked version 1 page should switch to the version 2 reference, because the limits and the field names on this page are out of date.

## 11 Time handling and errors

Version 1 returns time stamps without a Z at the end, although the values are in UTC. Some client libraries read such a value as local time and show the wrong hour. Version 1 also answers errors with a plain text message and the status code. It does not use the codes that are listed in API Error Codes.

## 12 Notes for support

Customers who still use version 1 should be told about the sunset date and asked which of their systems call it. The Telemetry Platform team keeps a list of keys that still call version 1 and contacts their owners. A customer who cannot move in time should speak to the team and not wait for the date.

## 13 Known problems

The field temperature is empty for a reading taken while the probe was recalibrating. Callers should skip such rows rather than treat them as zero. The readings endpoint is slow for trailers that have been parked for months, because it scans the whole history before it returns the first page.

Archive ref: qk82fa4d8951. Printed copies are not controlled.
