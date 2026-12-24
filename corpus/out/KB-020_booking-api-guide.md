Kestrel Cold Logistics is an invented company. Synthetic data.
---
Doc ID: KB-020
Title: Booking API Guide
Family: Booking API guide
Version: 3.1
Status: current
Effective from: 2025-04-22
Effective to: 
Owner: Customer Integration team
Review due: 2026-04-30
Supersedes: 
Superseded by: 
Access groups: support
---

# Booking API Guide

## 1 Purpose

The Booking API lets a carrier or a customer system reserve a dock slot at a Kestrel depot without phoning the depot desk. This guide is for support agents who answer questions from the people who build or run those client systems. It explains what a booking is, how it changes state, and what to say when a request is refused.

## 2 What a booking is

A booking holds one dock slot for one truck and one load type. It has a booking_id, a depot, a carrier name, a planned arrival time and a pallet count. The Dock Scheduler shows every booking as a block on the day view of its depot.

## 3 Reading a booking

- booking_id identifies the booking and is the value to ask a customer for.
- depot, carrier and load_type say where, who and what.
- planned_arrival is the time that the carrier asked for.
- slot_start is the start of the slot that the planner confirmed, which can differ from the request.
- pallets is the pallet count that the carrier gave.

Customers sometimes ask why the API shows a different arrival time than their own plan. The API keeps the time the carrier sent in planned_arrival, and the planner may move the slot. The time of the confirmed slot is in slot_start.

## 4 Dock and load types

Kestrel depots have three kinds of dock: chilled, frozen and ambient. A booking names one load type, and the planner matches it to a dock of the same kind. A load type that the depot cannot handle is refused when the planner looks at the request.

## 5 Booking states

- requested: the carrier has asked for a slot and the planner has not looked at it yet.
- confirmed: the planner has accepted the slot and the dock is held.
- checked_in: the truck has been registered at the gate.
- completed: the truck has left the dock.
- cancelled: the booking was withdrawn and the slot is free again.

## 6 Creating a booking

A client sends the depot, the carrier name, the planned arrival time, the load type and the pallet count. If the slot is free, the API answers with the new booking in the state requested. A booking request for a slot that is already taken is refused with code E2101. The answer lists the next free slots at the same depot.

Pallet counts above what the dock can lift in one slot are refused with code E2102. Customers who ship oversized loads should phone the depot desk, because the planner may split the load over two slots.

## 7 Checking in at the gate

When a truck arrives, the gate clerk finds the booking by booking_id or by the truck registration and marks it checked_in. The API shows the change of state within seconds, so a customer system can tell its driver that the truck has been registered.

## 8 Late arrivals and changes

A carrier whose truck will arrive late should change the planned arrival time through the API or phone the depot desk. The planner decides whether the slot can be kept or must be given to the next truck. A change made through the API shows up on the day view straight away.

The depot keeps a slot for a truck that checks in up to 30 minutes after the start of its booked slot. A truck that checks in later than that loses the slot, and the planner gives the door to the next truck in the queue. The carrier then books a new slot.

## 9 Cancelling a booking

A booking in the state confirmed can be cancelled by the carrier until the truck is checked in at the gate. After check-in, only the depot planner can cancel it. A cancelled booking cannot be reopened. The carrier must create a new one.

## 10 Rate limits and the Telemetry API

The Booking API has its own limit of 120 requests per minute for each API key, separate from the Telemetry API v2 limit stated in KB-018. A client that uses both APIs has two separate budgets.

## 11 Access and scopes

Clients use the same tokens as for the other Kestrel APIs. The scope bookings:write is needed to create, change or cancel a booking, and bookings:read is enough to look at one. Support agents have read access only, so they cannot change a booking through the API.

## 12 The Dock Scheduler

The Dock Scheduler is the planner's view of the same bookings. A change made in the scheduler shows up in the API, and a change made through the API shows up in the scheduler. Support agents cannot change a booking in the scheduler, but they can see every booking of a depot.

## 13 Questions from customers

Customers often ask why a booking they made last night is not on the day view. Check the booking state first. A booking in the state requested does not hold a dock until the planner confirms it. Ask the customer for the booking_id and look the booking up before you promise a slot.

Some customers want to book for a depot that does not handle their load type, for example a frozen load at a depot that only has chilled docks. The API accepts the request, but the planner will refuse it. Tell the customer early, and suggest the nearest depot that has a matching dock.

## 14 Contacts

Questions about the Booking API that this guide does not answer go to the Customer Integration team. Problems with a single booking go to the planner of the depot that holds it.

Archive ref: qkfd0f916bac. This document is reviewed on the date shown in the control block.
