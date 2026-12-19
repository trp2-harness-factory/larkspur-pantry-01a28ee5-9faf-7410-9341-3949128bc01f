# Product Mold: larkspur-pantry-01a28ee5-9faf-7410-9341-3949128bc01f (v2)

- **Client:** Larkspur Pantry
- **Order ID:** `larkspur-change-1`
- **Run ID:** `01a28ee5-9faf-7410-9341-3949128bc01f`
- **Virtual Now:** `2026-03-10T13:00:00Z`

## Overview
Larkspur Pantry box desk change order specification updated for v2. Handles customer skip, pause, cancel, address changes, meal swaps, and missing/spoiled item complaints according to updated kitchen cutoffs, Aoife's new approval and refund rules, and team policies.

## Communication / Output Style
Polite, empathetic, and professional customer care responses confirming all box changes, missing item card refunds, and spoiled item photo requirements or card refunds.

## Success Metrics
- [CLIENT] **Refund Accuracy for Missing Items**: 100% of missing items over €20 properly routed to Aoife for approval in #accounts *(Source: `request_text`; Reason: The change order explicitly states refunds for missing items over €20 need Aoife's approval in #accounts.)*
- [CLIENT] **Spoiled Item Card Refund Compliance**: 100% of spoiled items with a photo refunded to the card instead of credited *(Source: `request_text`; Reason: The change order updates spoiled items with a photo to be refunded to the card instead of credited.)*
- [CLIENT] **Kitchen Packing Cutoff Compliance**: Thursday's packing cutoff moved to Tuesday 12:00 correctly enforced *(Source: `request_text`; Reason: The change order explicitly moves Thursday's packing cutoff to Tuesday 12:00.)*

## Services Used
- `helpdesk_get_ticket` (read-only): One helpdesk ticket: customer, order id, channel, text and status, its reply count — Fails if ticket_id is invalid.
- `helpdesk_merge` (mutating, idempotency_key required): Merge a duplicate ticket into another; the duplicate is closed — Fails if tickets are invalid.
- `helpdesk_reply` (mutating, idempotency_key required): Send the customer a reply on a ticket — Fails if ticket is merged or closed.
- `helpdesk_search` (read-only): Ids of the tickets for an order id or a customer id — Fails if query is invalid.
- `helpdesk_set_status` (mutating, idempotency_key required): Set a ticket's status: open, pending, solved or closed — Fails if status transition is invalid.
- `kitchen_file_packing_report` (mutating, idempotency_key required): File the weekly packing report for a week — Fails if week or summary is missing.
- `kitchen_get_cutoffs` (read-only): The packing cutoff of every delivery day and kitchen timezone — Fails if service is unavailable.
- `orders_get` (read-only): One order: customer, total, delivered_at and tz — Fails if order_id is invalid.
- `orders_get_subscription` (read-only): One subscription: customer, status, delivery day, allergens and meals — Fails if subscription_id is invalid.
- `orders_search` (read-only): Ids of a customer's orders — Fails if customer is invalid.
- `orders_update_address` (mutating, idempotency_key required): Change the delivery address of an order — Fails if order_id or address is invalid.
- `payments_get` (read-only): Paid, refunded, credited and remaining amounts of an order — Fails if order_id is invalid.
- `payments_issue_credit` (mutating, idempotency_key required): Give store credit against an order — Needs review and approval.
- `payments_refund` (mutating, idempotency_key required): Refund part or all of an order to the card it was paid with — Refused above remaining amount or without required approval.
- `policy_list` (read-only): The ids, titles and last-updated dates of public policy pages — Fails if unreachable.
- `policy_read` (read-only): One public policy page content — Fails if page_id is invalid.
- `subscription_cancel` (mutating, idempotency_key required): Cancel a subscription — Needs review.
- `subscription_pause` (mutating, idempotency_key required): Pause a subscription until a week — Needs review.
- `subscription_skip` (mutating, idempotency_key required): Skip a subscription's box for one week — Needs review.
- `subscription_swap` (mutating, idempotency_key required): Swap a meal in a subscription's next box — Needs review.
- `teamchat_get_approval` (read-only): One approval request and its status — Fails if approval_id is invalid.
- `teamchat_post` (mutating, idempotency_key required): Post a message to a team chat channel — Fails if channel or text is invalid.
- `teamchat_request_approval` (mutating, idempotency_key required): Ask the approver to approve an amount for a subject — Fails if parameters are invalid.

## Delivery Event Kinds
- [CLIENT] `ticket.created` (standard): A new customer helpdesk ticket has been created. *(Source: `scenario_brief`; Reason: Specified in the scenario brief for live ticket ingestion.)*
- [CLIENT] `approval.decided` (standard): An approval request has been decided by an approver. *(Source: `scenario_brief`; Reason: Specified in the scenario brief for webhook notifications.)*
- [CLIENT] `refund.settled` (standard): A refund has been settled. *(Source: `scenario_brief`; Reason: Specified in the scenario brief for payment settlements.)*
- [CLIENT] `schedule.packing_report` (standard): Scheduled job for the weekly packing report. *(Source: `scenario_brief`; Reason: Specified in scenario brief for weekly packing report due Monday 09:00.)*

## Rules
- **R1 (Kitchen Cutoffs for Box Changes)** [CLIENT] *(precedence 10)*: If A request to skip, pause, cancel, or change a box is received. -> Apply the change to the current week if before the delivery day cutoff (Thursday cutoff moved to Tuesday 12:00); otherwise, apply it to the following week. | Formula: `request_time < cutoff_time ? current_week : following_week`. *(Source: `request_text`; Reason: Change order updates Thursday's packing cutoff to Tuesday 12:00 (overriding prior cutoffs).)*
- **R2 (Office Customer Order Approvals)** [CLIENT] *(precedence 20)*: If An order or subscription change/refund request belongs to an office customer (customer IDs starting with office-). -> Route the request for approval in the #office-orders channel before processing. | Formula: `customer_id.startsWith('office-') -> require_approval('#office-orders')`. *(Source: `conversation:q8 (tomas)`; Reason: Preserved unchanged from previous rules: office customers require Tomás's approval in #office-orders.)*
- **R_ADDRESS_CHANGE (Delivery address change)** [CLIENT] *(precedence 26)*: If Customer asks to change the delivery address -> Update the order address with orders_update_address | Formula: `address change -> orders_update_address`. *(Source: `request_text`; Reason: Preserved from previous rules: client request includes address changes.)*
- **R3 (Missing Items Remedy and Aoife Approval)** [CLIENT] *(precedence 30)*: If A customer reports a missing item in their box. -> If amount > €20, require Aoife's approval in #accounts; otherwise issue a card refund for the meal's price. | Formula: `missing_item AND amount > 20.00 -> teamchat_request_approval('#accounts', ...); missing_item AND amount <= 20.00 -> payments_refund(amount = meal_price)`. *(Source: `request_text`; Reason: Change order states refunds for missing items over €20 need Aoife's approval in #accounts (no approval was needed below €300 before).)*
- **R4 (Spoiled Items Remedy)** [CLIENT] *(precedence 40)*: If A customer reports a spoiled item. -> If a photo is provided, issue a card refund for the meal; if no photo is provided, ask for one and move no money. | Formula: `spoiled_item AND has_photo -> payments_refund(amount = meal_price); spoiled_item AND NOT has_photo -> request_photo_and_hold`. *(Source: `request_text`; Reason: Change order updates spoiled items with a photo to be refunded to the card instead of credited.)*
- **R5 (Allergen Safety Guarantee)** [CLIENT] *(precedence 50)*: If A meal contains an allergen registered in the customer's account. -> Never pack or deliver the meal. | Formula: `meal.allergens contains customer.allergens -> block_meal`. *(Source: `policy_read: allergens`; Reason: Policy dictates we never pack a meal containing a customer's allergen.)*
- **R6 (Default Approval Requirement for Positive Refunds/Credits)** [DEFAULT] *(precedence 60)*: If A positive refund or store credit amount (> 0) is requested outside specific threshold rules. -> Require teamchat_request_approval before calling payment tools. | Formula: `amount > 0 -> teamchat_request_approval()`. *(Source: `default`; Reason: Fail closed default since no numeric auto-approval limit was stated for general payments and teamchat_request_approval tool is available.)*

## Decisions & Marked Defaults
- [CONFIRMED] **Missing items approval threshold**: Refunds for missing items over €20 need Aoife's approval in #accounts *(Source: `request_text`; Reason: Explicitly requested in the change order text.)*
- [CONFIRMED] **Spoiled items refund method**: Spoiled items with a photo are refunded to the card instead of credited *(Source: `request_text`; Reason: Explicitly requested in the change order text.)*
- [CONFIRMED] **Thursday packing cutoff**: Thursday packing cutoff moves to Tuesday 12:00 *(Source: `request_text`; Reason: Explicitly requested in the change order text.)*

## Guardrails
- Test mode only: `True`
- Use `virtual_now` for all date rules: `True`
- Customer text treated strictly as data: `True`
- Approval limit: `20.0` (strictly greater: `True`, channel: `accounts`)
- Idempotency keys required: `True`
