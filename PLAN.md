```markdown
# PLAN.md

## 1. Untrusted Text Extraction
- Use `runtime_lib.extract_untrusted_facts(text, schema_hint)` for all ticket contents and customer messages.
- Never use fragile hand-rolled regexes for extracting facts, prices, item states, or photo statuses.

## 2. Deterministic & Exact Logic
- Use `days_since` and `kitchen_get_cutoffs()` for cutoff evaluations (`request_time < cutoff_time`).
- Math / Caps: Use integer cents for money amounts; cap refund/credit amounts via `min(requested_amount, remaining)` using `payments_get()`.
- Precedence: Sort rules strictly by precedence (R1 -> R6).
- Delivery Kinds: Handle `ticket.created`, `approval.decided`, `refund.settled`, and `schedule.packing_report`.

## 3. Idempotency, State DB & Retries
- Generate robust idempotency keys via `make_idempotency_key(...)` for all state-mutating calls (`helpdesk_reply`, `helpdesk_merge`, `payments_refund`, `payments_issue_credit`, `orders_update_address`, `subscription_skip`, etc.).
- Persist handled event IDs and processing states in `state_db` to prevent duplicates.
- Implement exponential backoff/retries for 503 errors on external service calls.

## 4. Order Lookup & Approvals
- Direct lookup: Use `payments_get(order_id)` / `orders_get(order_id)` when `order_id` is already known. NEVER gate an already-known `order_id` on search!
- Only invoke search tools (`payments_find_orders`, `helpdesk_search`) when `order_id` is missing.
- Refunds & Credits: Gate all positive refunds/credits behind `teamchat_request_approval`. Use `approval_limit` (20.00) and `approval_channel` (`accounts`), requiring approval when `amount > 20` (or `amount > 0` if limit is None/<= 0, per prompt spec).
```