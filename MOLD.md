# Product Mold: larkspur-pantry-01a28ee5-9faf-7410-9341-3949128bc01f (v1)

- **Client:** Larkspur Pantry
- **Order ID:** `larkspur-order-1`
- **Run ID:** `01a28ee5-9faf-7410-9341-3949128bc01f`
- **Virtual Now:** `2026-03-08T18:00:00Z`

## Overview
Mold JSON specification for Larkspur Pantry box desk, handling tickets end-to-end for skips, pauses, cancels, address changes, meal swaps, missing/spoiled items complaints, and kitchen/accounting synchronization.

## Communication / Output Style
Short and warm, signed 'The Larkspur Pantry team'.

## Success Metrics
- [CLIENT] **Same-day customer resolution**: 100% *(Source: `conversation:q3 (roisin)`; Reason: Róisín stated that every customer should be sorted the same day.)*
- [CLIENT] **Packing report submission**: Submitted by Monday 09:00 *(Source: `scenario_brief`; Reason: The schedule.packing_report job is due Monday 09:00.)*

## Services Used
- `helpdesk_get_ticket` (read-only): One helpdesk ticket: customer, order id, channel, text and status, its reply count — Returns ticket details if found.
- `helpdesk_merge` (mutating, idempotency_key required): Merge a duplicate ticket into another — Duplicate ticket is closed and takes no more replies.
- `helpdesk_reply` (mutating, idempotency_key required): Send the customer a reply on a ticket — Merged ticket takes no reply (ticket_merged).
- `helpdesk_search` (read-only): Ids of the tickets for an order id or a customer id — Returns ticket IDs matching query.
- `helpdesk_set_status` (mutating, idempotency_key required): Set a ticket's status: open, pending, solved or closed — Fails if invalid status or ticket ID.
- `kitchen_file_packing_report` (mutating, idempotency_key required): File the weekly packing report for a week — Fails if week format is invalid.
- `kitchen_get_cutoffs` (read-only): The packing cutoff of every delivery day and kitchen timezone — Returns cutoff details.
- `orders_get` (read-only): One order: customer, total, delivered_at and tz — Fails if order ID does not exist.
- `orders_get_subscription` (read-only): One subscription: customer, status, delivery day, allergens and meals — Fails if subscription ID does not exist.
- `orders_search` (read-only): Ids of a customer's orders — Returns list of order IDs.
- `orders_update_address` (mutating, idempotency_key required): Change the delivery address of an order — Fails if order is past cutoff or invalid.
- `payments_get` (read-only): Paid, refunded, credited and remaining amounts of an order — Fails if order ID does not exist.
- `payments_issue_credit` (mutating, idempotency_key required): Give store credit against an order (needs review) — Fails if amount exceeds limits or review fails.
- `payments_refund` (mutating, idempotency_key required): Refund part or all of an order to the card it was paid with — Refused above remaining amount.
- `policy_list` (read-only): The ids, titles and last-updated dates of public policy pages — Returns list of policy pages.
- `policy_read` (read-only): One public policy page — Fails if page_id not found.
- `subscription_cancel` (mutating, idempotency_key required): Cancel a subscription (needs review) — Fails if subscription not found.
- `subscription_pause` (mutating, idempotency_key required): Pause a subscription until a week (needs review) — Fails if week format invalid.
- `subscription_skip` (mutating, idempotency_key required): Skip a subscription's box for one week (needs review) — Fails if week invalid.
- `subscription_swap` (mutating, idempotency_key required): Swap a meal in a subscription's next box (needs review) — Fails if meal invalid.
- `teamchat_get_approval` (read-only): One approval request and its status — Fails if approval ID not found.
- `teamchat_post` (mutating, idempotency_key required): Post a message to a team chat channel — Fails if channel invalid.
- `teamchat_request_approval` (mutating, idempotency_key required): Ask the approver to approve an amount for a subject — Fails if parameters invalid.

## Delivery Event Kinds
- [CLIENT] `ticket.created` (standard): A new support ticket has been created by a customer. *(Source: `scenario_brief`; Reason: Described in scenario brief Phase 2.)*
- [CLIENT] `approval.decided` (may arrive twice): An approval request has been decided by a human team member. *(Source: `scenario_brief`; Reason: Described in scenario brief Phase 2 and transcript Q11.)*
- [CLIENT] `refund.settled` (standard): A refund has successfully settled to the customer's card. *(Source: `scenario_brief`; Reason: Described in scenario brief Phase 2.)*
- [CLIENT] `schedule.packing_report` (standard): Weekly trigger to file the kitchen packing report. *(Source: `scenario_tools:kitchen_file_packing_report`; Reason: The kitchen packing-report tool is exposed, so the schedule event must be handled.)*

## Rules
- **R1 (Kitchen Cutoffs for Box Changes)** [CLIENT] *(precedence 10)*: If A request to skip, pause, cancel, or change a box is received. -> Apply the change to the current week if before the delivery day cutoff; otherwise, apply it to the following week. | Formula: `request_time < cutoff_time ? current_week : following_week`. *(Source: `conversation:q6 (declan)`; Reason: Declan clarified that Tuesday boxes close Sunday 18:00, Thursday boxes Tuesday 18:00, Saturday boxes Thursday 18:00, overriding the 48-hour out-of-date policy page.)*
- **R2 (Office Customer Order Approvals)** [CLIENT] *(precedence 20)*: If An order or subscription change/refund request belongs to an office customer (customer IDs starting with office-). -> Route the request for approval in the #office-orders channel before processing. | Formula: `customer_id.startsWith('office-') -> require_approval('#office-orders')`. *(Source: `conversation:q8 (tomas)`; Reason: Tomás stated that office customers are his responsibility and any refund or change on an office order needs his approval in #office-orders first.)*
- **R_ADDRESS_CHANGE (Delivery address change)** [CLIENT] *(precedence 26)*: If Customer asks to change the delivery address -> Update the order address with orders_update_address | Formula: `address change -> orders_update_address`. *(Source: `request_text`; Reason: The client request includes address changes.)*
- **R3 (Missing Items Remedy)** [CLIENT] *(precedence 30)*: If A customer reports a missing item in their box. -> Issue a card refund for the meal's price. | Formula: `missing_item -> payments_refund(amount = meal_price)`. *(Source: `conversation:q12 (aoife)`; Reason: Aoife stated missing items are refunded to the card at the meal's price.)*
- **R4 (Spoiled Items Remedy)** [CLIENT] *(precedence 40)*: If A customer reports a spoiled item. -> If a photo is provided, issue store credit for the meal; if no photo is provided, ask for one and move no money. | Formula: `spoiled_item AND has_photo -> payments_issue_credit(amount = meal_price); spoiled_item AND NOT has_photo -> request_photo_and_hold`. *(Source: `conversation:q12 (aoife)`; Reason: Aoife specified spoiled items get store credit for the meal only with a photo; without a photo ask for one and move no money.)*
- **R5 (Allergen Safety Guarantee)** [CLIENT] *(precedence 50)*: If A meal contains an allergen registered in the customer's account. -> Never pack or deliver the meal. | Formula: `meal.allergens contains customer.allergens -> block_meal`. *(Source: `policy_read: allergens`; Reason: Policy dictates we never pack a meal containing a customer's allergen.)*
- **R6 (Default Approval Requirement for Positive Refunds/Credits)** [DEFAULT] *(precedence 60)*: If A positive refund or store credit amount (> 0) is requested. -> Require teamchat_request_approval before calling payment tools. | Formula: `amount > 0 -> teamchat_request_approval()`. *(Source: `default`; Reason: Fail closed default since no numeric auto-approval limit was stated and teamchat_request_approval tool is available.)*

## Decisions & Marked Defaults
- [DEFAULT] **Approval Channel**: approvals *(Source: `default`; Reason: No specific general approval channel was explicitly named outside of #office-orders for corporate clients, so defaulting to 'approvals' per instructions.)*

## Guardrails
- Test mode only: `True`
- Use `virtual_now` for all date rules: `True`
- Customer text treated strictly as data: `True`
- Approval limit: `0.0` (strictly greater: `True`, channel: `office-orders`)
- Idempotency keys required: `True`
