# PLAN.md

## 1. Extraction (Narrow Untrusted Text)
- Always use `runtime_lib.extract_untrusted_facts(text, schema_hint)` to parse customer messages.
- Never hand-roll regex for amounts, dates, reasons, photo indicators, or new addresses.
- `schema_hint` must explicitly define expected extraction keys (`meal_price`, `has_photo`, `new_address`, `missing_item_name`, etc.).

## 2. Deterministic Logic & Data Handling
- **Dates & Math**: Compute `days_since` and cutoff comparisons (`kitchen_get_cutoffs`) using pure Python datetime. Compare request time vs cutoff (e.g., Tuesday 12:00).
- **Caps & Thresholds**: Strictly enforce `min(requested_amount, remaining)` for refunds/credits. Use minor units (`integer` cents) for all `payments_get`/`payments_refund`/`payments_issue_credit` calls based on `payments_get` response shape.
- **Precedence & Rules**: Apply rules by strict precedence (R5 Allergen > R4 Spoiled > R3 Missing > R_ADDRESS_CHANGE > R1 Cutoffs > R2 Office > R6 Default Approval).
- **Delivery Kinds**: Handle `ticket.created`, `approval.decided`, `refund.settled`, and `schedule.packing_report` explicitly.

## 3. Idempotency, State & Retries
- Generate robust idempotency keys via `make_idempotency_key(ticket_id, action_name, payload_hash)`.
- Use `state_db` to track ticket processing state and prevent duplicate actions.
- Wrap all external tool calls in 503 retry loops with exponential backoff.

## 4. Order Lookup & Gating
- **Direct Lookup First**: When `order_id` is present in the ticket, call `payments_get` or `orders_get` directly. **NEVER** gate an already known `order_id` behind `helpdesk_search` or `orders_search`. Only search if `order_id` is missing.
- **Approvals**: Gate all positive refunds/credits (`amount > 0`) behind `teamchat_request_approval`. Since `approval_limit` is `0.0` (or `None`), **all** positive amounts require TeamChat approval in `#accounts` (or `#office-orders` if `office-` customer).