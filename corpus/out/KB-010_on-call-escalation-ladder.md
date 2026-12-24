Kestrel Cold Logistics is an invented company. Synthetic data.
---
Doc ID: KB-010
Title: On-call Escalation Ladder
Family: escalation-ladder
Version: 1.0
Status: current
Effective from: 2025-03-15
Effective to: 
Owner: 
Review due: 2026-03-15
Supersedes: 
Superseded by: 
Access groups: support
---

# On-call Escalation Ladder

## 1 Purpose

This ladder shows support agents who to call when a problem is too big or too technical for the support desk. It lists the levels, what belongs at each level and how to hand a case up. It does not replace the runbooks for alarms or disputes. It says where those runbooks end.

## 2 The levels

### 2.1 Support agent

The support agent takes the call, collects the facts and follows the runbook for the subject. Most calls end here. The agent escalates only when the runbook says so or when the agent cannot continue without a decision from someone else.

### 2.2 Depot shift lead

The depot shift lead acts at the trailer or in the cold room. The shift lead can close a door, check a unit, move a load and talk to the driver. Alarm cases that need someone on site go here first.

### 2.3 On-call telemetry engineer

Escalate to the on-call telemetry engineer when the alarm list or the Telemetry API has stopped updating. The engineer can see the telemetry service and can tell the difference between a trailer fault and a data fault. The engineer does not take customer calls.

### 2.4 Duty manager

Escalate to the duty manager when a load is at risk and the depot shift lead cannot be reached. The duty manager can send another depot to the trailer, speak to a customer's operations lead and approve unusual moves. The duty manager is the last level of the ladder.

## 3 How to escalate

Every escalation is made through the on-call page and never by a private message. The page goes to the person on call for that level and leaves a record. A private message may be missed and leaves no record that the case was passed on.

An escalation note states the trailer or consignment, what was seen, what was tried and what is needed. Write it so that someone who has not seen the case can act on it without calling you back.

- Page the level that fits the problem. Do not skip a level unless the runbook says so or the level below cannot be reached.
- Say in the page which earlier levels were tried.
- Stay available by phone after you have paged.

## 4 After the page

The agent who escalates stays on the case until the next level has accepted it. The next level confirms acceptance in the page thread. If no one accepts, the agent pages the next level up and says so in the thread.

When the case is handed over, the agent writes in the ticket who accepted it and at what level. The agent then tells the customer who is now looking at the case, if the customer has asked.

## 5 Response expectations

Each level responds as fast as the problem requires. A load that is at risk comes before a question about a report, and the person who takes the page decides the order of work. The agent who paged keeps the customer informed of what is known and of who is acting.

If a page is not accepted, the agent does not wait in silence. The agent pages again, then pages the next level up and records each step in the ticket.

A page must be accepted within 15 minutes, and the agent pages again if it is not. The agent then pages the next level up and records each page in the ticket.

## 6 When not to escalate

Do not escalate because a customer is upset. Escalate because the case needs a decision or a skill that the level below does not have. A customer who is upset needs a clear account of what is known and who is acting, and the agent can give that without paging anyone.

- Do not page the telemetry engineer for a single trailer that reports no data. Ask the fleet desk first, because the cause is often the trailer and not the service.
- Do not page the duty manager for a question about policy. Ask the support lead.
- Do not page the same level twice for the same case unless something new has happened.

## 7 A page that works

A good page reads like this. Trailer with a rising return-air trend at a customer yard. The driver cannot be reached and the depot shift lead does not answer. The door sensor reports open. I tried the depot desk and the fleet desk. I need the duty manager to send someone to the trailer. The agent who wrote it is on the line.

A weak page says only that a trailer has a problem. The person who takes it has to call back to learn what the problem is, and the case loses time.

## 8 Handover between shifts

An open escalation is listed in the shift handover. The incoming agent reads the page thread, confirms with the level that holds the case and continues as the contact for the customer.

## 9 Contacts

The rota for each level is kept in the on-call tool. This page lists roles and not names. Do not copy names or telephone numbers into tickets. The tool shows who is on call at the moment you page.

Archive ref: qkcef7b0e78c. Check the document library for the current version before acting on this page.
