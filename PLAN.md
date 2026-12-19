```markdown
# PLAN.md - Larkspur Pantry App

## 1. Untrusted-Text Extraction
- Use `runtime_lib.extract_untrusted_facts(text, schema_hint)` for all customer messages.
- Schema hint structure:
  ```json
  {
    "action_type": "string (skip|pause|cancel|address_change|swap|missing_item|spoiled_item)",
    "target_week": "string | null",
    "new_address": "string | null",
    - "meal_name": "string | null",
    "has_photo": "bool",
    "item_price_cents": "integer | null"
  }
  ```
- NEVER use fragile manual regexes for parsing refund amounts or item requests.

## 2. Deterministic Logic & Caps
- **Dates & Cutoffs**: Fetch cutoffs via `kitchen_get_cutoffs()`. Use `days_since` and `request_time < cutoff_time ? current_week : following_week`.
- **Math & Caps**: 
  - Cap refunds and credits: `actual_amount = min(requested_amount, remaining_amount)` from `payments_get(order_id)`.
  - Ensure all `amount` units are **integer cents** (convert float dollars from Mold rules/services if necessary).
- **Precedence**: Evaluate rules strictly by precedence (Kitchen Cutoffs [10] -> Office Approvals [20] -> Address Change [26] -> Missing Items [30] -> Spoiled Items [40] -> Allergen Safety [50] -> Default Approval [60]).

## 3. Idempotency, State DB, & Retries
- Generate keys: `make_idempotency_key(ticket_id, action_name, target_id)`.
- Use `state_db` to record processed `ticket_id` and idempotency keys to guarantee duplicate safety across all delivery kinds (`ticket.created`, `approval.decided`, `refund.settled`, `schedule.packing_report`).
- Wrap all external service calls with robust 503 retry/backoff logic.

## 4. Order Lookup & Gated Approvals
- **Order Lookup**: Direct order lookup via `payments_get(order_id)` / `orders_get(order_id)` when `order_id` is present on the ticket/event. ONLY fallback to `payments_find_orders` / `helpdesk_search` when `order_id` is missing. NEVER gate an already-known `order_id` on search.
- **Delivery Kinds**: Handle `ticket.created`, `approval.decided`, `refund.settled`, and `schedule.packing_report` (filing weekly packing reports via `kitchen_file_packing_report`).
- **Approvals**: Gate all positive refunds/credits (> 0) behind `teamchat_request_approval` (using `approval_limit` and `approval_channel` config: since `approval_limit: 0.0` with `strictly_greater: true`, ALL positive amounts > 0 require `teamchat_request_approval`).
```