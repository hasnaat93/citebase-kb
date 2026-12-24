Kestrel Cold Logistics is an invented company. Synthetic data.
---
Doc ID: KB-001
Title: Reefer Door-Open Alarm Response (Support Runbook)
Family: door-open-alarm
Version: 1.4
Status: current
Effective from: 2025-04-01
Effective to: 
Owner: Support Operations
Review due: 2026-04-01
Supersedes: 
Superseded by: 
Access groups: support
---

# Reefer Door-Open Alarm Response (Support Runbook)

## 1 Purpose and scope

This runbook is for support agents who take calls about reefer trailers that show a door-open alarm. It explains what the alarm means, what to check on the first call and how to pass the case to a depot. It does not cover temperature alarms, power alarms or sensor faults, which have their own pages in the document library.

Support agents work from the alarm list in Kestrel Fleet Telemetry. Depot staff act on the same alarm at the trailer. This page describes the support side only: what to ask, what to record and what to say to the customer.

## 2 What the alarm means

### 2.1 Door state and alarm state

Every Kestrel reefer trailer has a door sensor on each rear door. Some trailers also have one on the side door. Kestrel Fleet Telemetry reports the door state once per reading cycle. A door-open state is cleared only when the door sensor reports closed for a full reading cycle. The state is what the sensor sees. The alarm is raised by the telemetry rules when the state has lasted long enough to matter.

### 2.2 Alarm threshold

The door-open alarm fires after 10 minutes of continuous door-open state on a reefer trailer. The timer starts at the first reading that shows an open door and starts again if the state clears. The alarm appears in the alarm list with the trailer number, the depot and the time the state began.

#### 2.2.1 Normal door activity

A short door-open state during loading or unloading is normal. Dock staff open the doors many times a day. The alarm is meant to catch doors that were left open, not doors that are in use.

### 2.3 What the alarm does not tell you

A door-open alarm says that a door may have been left open and does not say that the load has warmed up. Product temperature is read from the return-air sensor and the load sensors, which is a separate question. Look at the temperature trend before you tell a customer anything about the product, and never guess.

The alarm also does not say who left the door open. Drivers and dock staff both work at the same trailer, so leave blame out of the ticket and write down only what you were told.

## 3 First call checks

Work through these checks in order. Most calls need only the first four.

- Confirm the trailer number and the depot from the alarm list.
- Ask the driver, or the dock lead if the trailer is parked, whether the doors are open or closed right now.
- Ask whether the reefer unit is running before you open a ticket. A running unit with open doors loses cold air quickly. A stopped unit loses it more slowly but cannot recover.
- Look at the return-air temperature trend for the last hour in Kestrel Fleet Telemetry and note whether it is flat, rising or falling.
- Check the booking record for a planned stop that explains an open door, such as a live unload or a customer inspection.
- Check whether the trailer already has an open ticket for the same alarm.

### 3.1 Cases that go to the depot at once

- The trailer is parked at a depot with its doors open and nobody is near it.
- The driver cannot be reached and the temperature trend is rising.
- The same trailer has raised the alarm twice in one shift.
- The customer reports that the load is visibly affected.

## 4 Opening the ticket

Open the ticket in the Alarm Desk queue with the category Door State. Add the trailer number, the depot, the time the alarm was raised and what the driver or dock lead told you. Do not paste temperature readings into the ticket unless you are asked to. The telemetry record holds them and the ticket only needs to point to it.

A ticket stays open while the door-open state continues. Close it only after the door sensor has reported closed and the depot has noted who closed the door.

## 5 Talking to the customer

### 5.1 Notification

Customers often ask whether they must be told about an alarm. This runbook does not set a customer notification time; notification follows the terms agreed with each customer. Those terms are kept by the account team. If you do not know the terms for a customer, say so and pass the question to the account team instead of giving a time from memory.

### 5.2 What to say

Give the facts you have: the trailer number, the time the alarm was raised, what the door sensor shows now and what the driver says. Say what you do not know. Do not promise that the load is safe and do not say that it is spoiled. Both statements belong to the quality team after it has seen the temperature record.

If the customer asks for the temperature record, say that the account team will send it. Support agents do not send telemetry exports.

## 6 Handover and records

Every door-open alarm that reaches a ticket needs three things in the record: the state of the door when you first looked, the action you asked for and the name of the depot contact who accepted the case. A handover without a named contact is not finished.

- Write times as they appear in the alarm list, in the depot's local time.
- Link the ticket to the trailer, not to the load, so that the next shift can find it from the alarm list.
- If the depot disagrees with what the alarm list shows, record both views and leave the alarm list as it is.

## 7 Two examples

A driver calls from a customer's yard. The alarm list shows a door-open alarm on the trailer. The driver says the doors are shut, and the door sensor still reports open. Ask the driver to look at the magnet on the door frame. If the doors are shut and the sensor is wrong, open the ticket with the category Sensor Fault, say in the ticket that the alarm is probably false and leave the repair to the telemetry engineers.

A dock lead at a depot calls to say that a trailer was left with its doors open over a break and has now been closed. Ask whether the unit was running, write the answer in the ticket and note the time the doors were closed. Tell the dock lead that the ticket will be closed once the door sensor reports closed.

## 8 Out of scope

This page does not cover alarms from cold rooms inside depots. Those are handled by depot staff. Support agents who receive a call about a cold room should take the depot name and the room and pass the call to the depot at once.

Archive ref: qk6a1ed3379c. Check the document library for the current version before acting on this page.
