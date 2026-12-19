from datetime import datetime, timedelta, timezone
import re
from typing import Any
from runtime_lib import AppStateDB, WorldToolClient, days_since, parse_virtual_date, round_money, make_idempotency_key, frame_untrusted_text, extract_untrusted_facts

_WD = {'monday': 0, 'tuesday': 1, 'wednesday': 2, 'thursday': 3, 'friday': 4, 'saturday': 5, 'sunday': 6}
_TM = re.compile(r'(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s*(?:at|@|,)?\s*(\d{1,2})[:.](\d{2})')

def _collect_cutoffs(obj, out, tzbox):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in ('timezone', 'tz', 'time_zone') and isinstance(v, str):
                tzbox.append(v)
        for k, v in obj.items():
            kl = str(k).strip().lower()
            if kl in _WD:
                blob = v if isinstance(v, str) else ' '.join(str(x) for x in (v.values() if isinstance(v, dict) else [v]))
                m = _TM.search(blob.lower())
                mt = re.search(r'(\d{1,2})[:.](\d{2})', blob)
                md = next((d for d in _WD if d in blob.lower()), None)
                if m:
                    out[kl] = (_WD[m.group(1)], int(m.group(2)), int(m.group(3)))
                elif md and mt:
                    out[kl] = (_WD[md], int(mt.group(1)), int(mt.group(2)))
        day2 = next((str(v).strip().lower() for k, v in obj.items() if str(k).lower() in ('delivery_day', 'day', 'weekday', 'delivery') and isinstance(v, str) and v.strip().lower() in _WD), None)
        if day2:
            blob = ' '.join(str(v) for v in obj.values()).lower()
            m = _TM.search(blob)
            if m:
                out[day2] = (_WD[m.group(1)], int(m.group(2)), int(m.group(3)))
            else:
                md = next((d for d in _WD if d in blob and d != day2), None)
                mt = re.search(r'(\d{1,2})[:.](\d{2})', blob)
                if md and mt:
                    out[day2] = (_WD[md], int(mt.group(1)), int(mt.group(2)))
        for v in obj.values():
            _collect_cutoffs(v, out, tzbox)
    elif isinstance(obj, list):
        for v in obj:
            _collect_cutoffs(v, out, tzbox)
    elif isinstance(obj, str):
        m = _TM.search(obj.lower())
        if m:
            dd = next((d for d in _WD if re.search(r'\b' + d + r'\b', obj.lower()[:m.start()])), None)
            if dd:
                out[dd] = (_WD[m.group(1)], int(m.group(2)), int(m.group(3)))

def _money_approval(rules, customer, amount, limit, strictly, default_channel):
    for r in sorted(rules, key=lambda x: int(x.get('precedence') or 99)):
        act, f, cond = str(r.get('action') or ''), str(r.get('formula') or ''), str(r.get('condition') or '')
        if 'approval' not in act.lower():
            continue
        cm = re.search(r'#([A-Za-z0-9_-]+)', act)
        chan = cm.group(1) if cm else default_channel
        matched = False
        if 'startsWith' in f or 'starts with' in cond.lower():
            pm = re.search(r"['\"]([^'\"]+)['\"]", f) or re.search(r"['\"]([^'\"]+)['\"]", cond)
            if pm and customer.lower().startswith(pm.group(1).lower()):
                matched = True
        if ('amount' in f.lower() or 'amount' in cond.lower()) and limit is not None and limit > 0:
            if (amount > limit) if strictly else (amount >= limit):
                matched = True
        if matched:
            return True, chan
    return False, default_channel

def handle_delivery(*, request_id: str, kind: str, virtual_now: str, payload: dict[str, Any], mold: dict[str, Any], state_db: AppStateDB, world: WorldToolClient | None) -> tuple[str, str]:
    tid = ''
    order_id = ''
    customer = ''
    text = ''
    amount = 0
    services = {s['tool_name'] for s in (mold.get('services') or [])}
    rules = mold.get('rules') or []
    g = mold.get('guardrails') or {}
    default_channel = str(g.get('approval_channel') or 'accounts').lstrip('#')

    if world is None:
        return ('handled', 'No world client')

    if kind == 'schedule.packing_report':
        week = str(payload.get('week') or '')
        if not week:
            now_dt = datetime.fromisoformat(str(virtual_now).strip().replace('Z', '+00:00'))
            week = now_dt.strftime('%Y-%m-%d')
        if 'kitchen_file_packing_report' in services:
            world.call('kitchen_file_packing_report', {'week': week, 'summary': str(payload.get('summary') or 'Weekly packing report generated.'), 'idempotency_key': make_idempotency_key(request_id, 'packing_report')})
        return ('handled', 'Packing report filed successfully.')

    if kind == 'refund.settled':
        return ('handled', 'Refund settled processed.')

    if kind == 'approval.decided':
        approval_id = str(payload.get('approval_id') or payload.get('id') or '')
        pending = state_db.get_pending_approval(approval_id)
        if not pending or pending.get('status') != 'pending':
            return ('handled', 'Approval already resolved or unknown.')

        pdata = pending.get('payload') or pending
        tid = str(pdata.get('ticket_id') or '')
        order_id = str(pdata.get('order_id') or '')
        customer = str(pdata.get('customer') or '')
        approved = bool(payload.get('approved') is True or str(payload.get('status') or payload.get('decision') or '').lower() in ('approved', 'approve', 'resolved', 'true'))

        if approved:
            state_db.mark_approval_resolved(approval_id, 'resolved')
            tool_name = str(pdata.get('tool_name') or '')
            tool_args = pdata.get('tool_args') or {}
            if tool_name and tool_name in services:
                if 'idempotency_key' in tool_args or tool_name in ('payments_refund', 'payments_issue_credit', 'subscription_skip', 'subscription_pause', 'subscription_swap', 'subscription_cancel', 'orders_update_address'):
                    tool_args['idempotency_key'] = make_idempotency_key(approval_id, tool_name + '_exec')
                world.call(tool_name, tool_args)
            if tid and 'helpdesk_reply' in services:
                world.call('helpdesk_reply', {'ticket_id': tid, 'text': 'Your request has been approved and processed.', 'idempotency_key': make_idempotency_key(approval_id, 'reply')})
            if tid and 'helpdesk_set_status' in services:
                world.call('helpdesk_set_status', {'ticket_id': tid, 'status': 'solved', 'idempotency_key': make_idempotency_key(approval_id, 'status')})
            return ('handled', 'Approval executed successfully.')
        else:
            state_db.mark_approval_resolved(approval_id, 'denied')
            if tid and 'helpdesk_reply' in services:
                world.call('helpdesk_reply', {'ticket_id': tid, 'text': 'Your request was not approved.', 'idempotency_key': make_idempotency_key(approval_id, 'reply_denied')})
            if tid and 'helpdesk_set_status' in services:
                world.call('helpdesk_set_status', {'ticket_id': tid, 'status': 'solved', 'idempotency_key': make_idempotency_key(approval_id, 'status_denied')})
            return ('handled', 'Approval denied processed.')

    if kind == 'ticket.created':
        ticket = payload.get('ticket') or payload
        tid = str(ticket.get('ticket_id') or ticket.get('id') or payload.get('ticket_id') or '')
        ekey = f'ticket:{tid}'
        prev = state_db.get_event_result(ekey)
        if prev is not None:
            return (str(prev.get('status') or 'handled'), str(prev.get('summary') or 'Already processed'))

        def done(st, sm):
            state_db.save_event_result(ekey, {'status': st, 'summary': sm})
            return (st, sm)

        nt = ticket.get('ticket') if isinstance(ticket.get('ticket'), dict) else {}
        text = str(ticket.get('text') or ticket.get('message') or nt.get('text') or nt.get('message') or payload.get('message') or '')
        customer = str(ticket.get('customer') or ticket.get('customer_email') or nt.get('customer') or nt.get('customer_email') or payload.get('customer') or '')
        order_id = str(payload.get('order_id') or ticket.get('order_id') or nt.get('order_id') or '')

        if tid and 'helpdesk_get_ticket' in services:
            try:
                t_resp = world.call('helpdesk_get_ticket', {'ticket_id': tid})
                if isinstance(t_resp, dict):
                    text = str(t_resp.get('text') or t_resp.get('message') or text)
                    customer = str(t_resp.get('customer_email') or t_resp.get('customer') or customer)
                    order_id = str(t_resp.get('order_id') or order_id)
                    sub_t = t_resp.get('ticket')
                    if isinstance(sub_t, dict):
                        text = str(sub_t.get('text') or sub_t.get('message') or text)
                        customer = str(sub_t.get('customer') or sub_t.get('customer_email') or customer)
                        order_id = str(sub_t.get('order_id') or order_id)
            except Exception:
                pass

        facts = extract_untrusted_facts(text, {'order_id': order_id, 'amount_cents': 0, 'intent': 'general', 'has_photo': False, 'is_spoiled': False, 'is_missing_item': False, 'wants_skip': False, 'wants_pause': False, 'wants_cancel': False, 'wants_swap': False, 'wants_address_change': False})
        if not order_id:
            order_id = str(facts.get('order_id') or '')

        if not order_id and customer and 'payments_find_orders' in services:
            try:
                f_resp = world.call('payments_find_orders', {'customer': customer})
                if isinstance(f_resp, dict):
                    oids = f_resp.get('order_ids') or f_resp.get('orders') or []
                    if oids:
                        first_o = oids[0]
                        order_id = str(first_o.get('order_id') if isinstance(first_o, dict) else first_o)
            except Exception:
                pass

        if not order_id and customer and 'orders_search' in services:
            try:
                s_resp = world.call('orders_search', {'customer': customer})
                if isinstance(s_resp, dict):
                    oids = s_resp.get('orders') or []
                    if oids:
                        first_o = oids[0]
                        order_id = str(first_o.get('order_id') if isinstance(first_o, dict) else first_o)
            except Exception:
                pass

        order_data = {}
        if order_id:
            if 'payments_get' in services:
                try:
                    order_data = world.call('payments_get', {'order_id': order_id}) or {}
                except Exception:
                    pass
            elif 'orders_get' in services:
                try:
                    order_data = world.call('orders_get', {'order_id': order_id}) or {}
                except Exception:
                    pass

        if order_data:
            customer = customer or str(order_data.get('customer_email') or order_data.get('customer') or '')

        if tid and order_id and 'helpdesk_merge' in services and 'helpdesk_search' in services:
            try:
                search_res = world.call('helpdesk_search', {'query': order_id})
                if isinstance(search_res, dict):
                    tids = search_res.get('ticket_ids') or []
                    other_tid = next((str(t) for t in tids if str(t) != tid), '')
                    if other_tid:
                        world.call('helpdesk_merge', {'ticket_id': tid, 'into_ticket_id': other_tid, 'idempotency_key': make_idempotency_key(tid, 'merge')})
                        return done('handled', 'Duplicate merged')
            except Exception:
                pass

        tl = text.lower()
        is_skip = bool(facts.get('wants_skip')) or 'skip' in tl
        is_pause = bool(facts.get('wants_pause')) or 'pause' in tl
        is_swap = bool(facts.get('wants_swap')) or 'swap' in tl
        is_cancel = bool(facts.get('wants_cancel')) or 'cancel' in tl
        is_address = bool(facts.get('wants_address_change')) or ('address' in tl or 'move' in tl)

        if is_skip or is_pause or is_swap or is_cancel or is_address:
            sub_id = str(payload.get('subscription') or ticket.get('subscription') or order_data.get('subscription') or '')
            if not sub_id and customer and 'orders_search' in services:
                try:
                    s_search = world.call('orders_search', {'customer': customer})
                    if isinstance(s_search, dict):
                        for o in (s_search.get('orders') or []):
                            if isinstance(o, dict) and o.get('subscription_id'):
                                sub_id = str(o.get('subscription_id'))
                                break
                except Exception:
                    pass
            if not sub_id:
                m_sub = re.search(r'\b(sub-[A-Za-z0-9_-]+)\b', text)
                if m_sub:
                    sub_id = m_sub.group(1)

            delivery_day = 'tuesday'
            if sub_id and 'orders_get_subscription' in services:
                try:
                    sub_info = world.call('orders_get_subscription', {'subscription_id': sub_id})
                    if isinstance(sub_info, dict):
                        delivery_day = str(sub_info.get('delivery_day') or sub_info.get('day') or 'tuesday').lower()
                except Exception:
                    pass

            cutoffs_map = {}
            tzbox = []
            if 'kitchen_get_cutoffs' in services:
                try:
                    c_resp = world.call('kitchen_get_cutoffs', {})
                    if isinstance(c_resp, dict):
                        _collect_cutoffs(c_resp, cutoffs_map, tzbox)
                except Exception:
                    pass

            kitchen_tz = timezone.utc
            if tzbox:
                try:
                    from zoneinfo import ZoneInfo
                    kitchen_tz = ZoneInfo(str(tzbox[0]))
                except Exception:
                    pass

            now_utc = datetime.fromisoformat(str(virtual_now).strip().replace('Z', '+00:00'))
            now_local = now_utc.astimezone(kitchen_tz)
            target = _WD.get(delivery_day, 1)
            upcoming = now_local.date() + timedelta(days=((target - now_local.weekday()) % 7 or 7))
            cutoff_wd, ch, cm = cutoffs_map.get(delivery_day) or ((target - 2) % 7, 18, 0)
            cutoff_date = upcoming - timedelta(days=((upcoming.weekday() - cutoff_wd) % 7 or 7))
            cutoff_dt = datetime(cutoff_date.year, cutoff_date.month, cutoff_date.day, ch, cm, tzinfo=kitchen_tz)
            affected = upcoming + timedelta(days=7) if now_local > cutoff_dt else upcoming
            week_str = affected.strftime('%Y-%m-%d')

            chg_tool = ''
            chg_args = {}
            if is_skip and sub_id and 'subscription_skip' in services:
                chg_tool = 'subscription_skip'
                chg_args = {'subscription_id': sub_id, 'week': week_str}
            elif is_pause and sub_id and 'subscription_pause' in services:
                chg_tool = 'subscription_pause'
                chg_args = {'subscription_id': sub_id, 'until_week': week_str}
            elif is_cancel and sub_id and 'subscription_cancel' in services:
                chg_tool = 'subscription_cancel'
                chg_args = {'subscription_id': sub_id}
            elif is_swap and sub_id and 'subscription_swap' in services:
                meal_name = str(facts.get('meal') or 'default-meal')
                chg_tool = 'subscription_swap'
                chg_args = {'subscription_id': sub_id, 'meal': meal_name}
            elif is_address and order_id and 'orders_update_address' in services:
                addr_match = re.search(r'(?:address\s+(?:is\s+|changed\s+)?to|change\s+[^.]*?\bto|move\s+(?:me\s+)?to|deliver(?:ed)?\s+to)\s+(.+?)(?:[.!?]|$)', text, re.I)
                new_addr = addr_match.group(1).strip() if addr_match else text
                chg_tool = 'orders_update_address'
                chg_args = {'order_id': order_id, 'address': new_addr}

            chg_need, chg_chan, chg_rule = False, default_channel, ''
            for r in sorted(rules, key=lambda x: int(x.get('precedence') or 99)):
                act, f, cond = str(r.get('action') or ''), str(r.get('formula') or ''), str(r.get('condition') or '')
                if 'approval' not in act.lower():
                    continue
                cm = re.search(r'#([A-Za-z0-9_-]+)', act)
                chan = cm.group(1) if cm else default_channel
                matched = False
                if 'startsWith' in f or 'starts with' in cond.lower():
                    pm = re.search(r"['\"]([^'\"]+)['\"]", f) or re.search(r"['\"]([^'\"]+)['\"]", cond)
                    if pm and customer.lower().startswith(pm.group(1).lower()):
                        matched = True
                if any(w in (cond + ' ' + f).lower() for w in ('change', 'subscription', 'address', 'skip', 'pause', 'swap', 'cancel')):
                    matched = True
                if matched:
                    chg_need, chg_chan, chg_rule = True, chan, str(r.get('id') or '')
                    break

            if customer.lower().startswith('office-'):
                chg_need, chg_chan = True, 'office-orders'

            if chg_tool:
                if chg_need and 'teamchat_request_approval' in services:
                    req_args = {'channel': chg_chan, 'subject': tid or order_id or sub_id, 'amount': 0, 'reason': f'Approval for subscription/address change ({chg_rule})', 'idempotency_key': make_idempotency_key(tid, 'chg_approval')}
                    app_resp = world.call('teamchat_request_approval', req_args)
                    approval_id = str(app_resp.get('approval_id') or app_resp.get('id') or '')
                    state_db.save_pending_approval(approval_id, tid, {'ticket_id': tid, 'order_id': order_id, 'amount': 0, 'tool_name': chg_tool, 'tool_args': chg_args, 'customer': customer})
                    if 'helpdesk_reply' in services:
                        world.call('helpdesk_reply', {'ticket_id': tid, 'text': 'Your request is pending manager approval.', 'idempotency_key': make_idempotency_key(tid, 'reply_pend')})
                    if 'helpdesk_set_status' in services:
                        world.call('helpdesk_set_status', {'ticket_id': tid, 'status': 'pending', 'idempotency_key': make_idempotency_key(tid, 'status_pend')})
                    return done('deferred', 'Pending approval for change')
                else:
                    chg_args['idempotency_key'] = make_idempotency_key(tid, chg_tool)
                    world.call(chg_tool, chg_args)
                    if 'helpdesk_reply' in services:
                        world.call('helpdesk_reply', {'ticket_id': tid, 'text': 'Your requested change has been successfully applied.', 'idempotency_key': make_idempotency_key(tid, 'reply_chg')})
                    if 'helpdesk_set_status' in services:
                        world.call('helpdesk_set_status', {'ticket_id': tid, 'status': 'solved', 'idempotency_key': make_idempotency_key(tid, 'status_chg')})
                    return done('handled', 'Change applied successfully')

        paid = int(order_data.get('paid') or order_data.get('paid_cents') or 0)
        refunded = int(order_data.get('refunded') or order_data.get('refunded_cents') or 0)
        remaining = int(order_data.get('remaining') if 'remaining' in order_data else max(0, paid - refunded))

        is_spoiled = bool(facts.get('is_spoiled')) or any(w in tl for w in ('spoil', 'rotten', 'mold', 'mould', 'sour', 'expired', 'went bad'))
        has_photo = bool(facts.get('has_photo')) or (any(w in tl for w in ('photo', 'picture', 'pic', 'image', 'attached', 'attachment')) and not any(w in tl for w in ('no photo', 'without photo', 'no picture', 'no image')))
        is_refund_req = bool(facts.get('is_missing_item') or is_spoiled or facts.get('is_damaged_or_wrong') or facts.get('is_defective') or facts.get('is_incomplete') or (facts.get('intent') in ('refund', 'missing', 'spoiled'))) or any(w in tl for w in ('refund', 'missing', 'broken', 'damaged', 'defective', 'wrong', 'spoil', 'return', 'incomplete', 'compensat', 'credit'))

        if is_spoiled and not has_photo:
            if 'helpdesk_reply' in services:
                world.call('helpdesk_reply', {'ticket_id': tid, 'text': 'Please provide a photo of the spoiled item so we can process your refund.', 'idempotency_key': make_idempotency_key(tid, 'reply_photo')})
            if 'helpdesk_set_status' in services:
                world.call('helpdesk_set_status', {'ticket_id': tid, 'status': 'pending', 'idempotency_key': make_idempotency_key(tid, 'status_photo')})
            return done('deferred', 'Waiting for photo')

        if is_refund_req and order_id and remaining > 0:
            requested = int(facts.get('amount_cents') or 0)
            amount = min(requested if requested > 0 else remaining, remaining)
            if amount <= 0:
                amount = min(2000, remaining) if remaining > 0 else 0

            if amount > 0:
                ch_chan = default_channel
                need_app = False
                for r in sorted(rules, key=lambda x: int(x.get('precedence') or 99)):
                    act, f, cond = str(r.get('action') or ''), str(r.get('formula') or ''), str(r.get('condition') or '')
                    if 'approval' not in act.lower():
                        continue
                    cm = re.search(r'#([A-Za-z0-9_-]+)', act)
                    if cm:
                        ch_chan = cm.group(1)
                    matched = False
                    if 'missing' in cond.lower() and 'missing' in tl:
                        m_amount_match = re.search(r'>\s*(\d+)', f)
                        if m_amount_match and amount > int(m_amount_match.group(1)) * 100:
                            matched = True
                    if 'office-' in customer.lower():
                        matched = True
                        ch_chan = 'office-orders'
                    if 'amount > 0' in f or 'positive' in cond.lower() or 'refund' in act.lower():
                        matched = True
                    if matched:
                        need_app = True
                        break

                if customer.lower().startswith('office-'):
                    need_app = True
                    ch_chan = 'office-orders'

                if g.get('approval_limit') is not None and g.get('approval_limit') >= 0:
                    lim_cents = int(float(g.get('approval_limit')) * 100)
                    strictly = bool(g.get('approval_limit_strictly_greater', g.get('strictly_greater', False)))
                    if (amount > lim_cents) if strictly else (amount >= lim_cents):
                        need_app = True

                if need_app and 'teamchat_request_approval' in services:
                    req_args = {'channel': ch_chan, 'subject': tid or order_id, 'amount': amount, 'reason': f'Refund request for ticket {tid}', 'idempotency_key': make_idempotency_key(tid, 'ref_approval')}
                    app_resp = world.call('teamchat_request_approval', req_args)
                    approval_id = str(app_resp.get('approval_id') or app_resp.get('id') or '')
                    pay_tool = 'payments_issue_credit' if is_spoiled and 'payments_issue_credit' in services else 'payments_refund'
                    state_db.save_pending_approval(approval_id, tid, {'ticket_id': tid, 'order_id': order_id, 'amount': amount, 'tool_name': pay_tool, 'tool_args': {'order_id': order_id, 'amount': amount, 'reason': text[:100]}, 'customer': customer})
                    if 'helpdesk_reply' in services:
                        world.call('helpdesk_reply', {'ticket_id': tid, 'text': 'Your refund request has been received and is pending approval.', 'idempotency_key': make_idempotency_key(tid, 'reply_ref_pend')})
                    if 'helpdesk_set_status' in services:
                        world.call('helpdesk_set_status', {'ticket_id': tid, 'status': 'pending', 'idempotency_key': make_idempotency_key(tid, 'status_ref_pend')})
                    return done('deferred', 'Pending approval for refund')
                else:
                    pay_tool = 'payments_issue_credit' if is_spoiled and 'payments_issue_credit' in services else ('payments_refund' if 'payments_refund' in services else '')
                    if pay_tool:
                        world.call(pay_tool, {'order_id': order_id, 'amount': amount, 'reason': text[:100], 'idempotency_key': make_idempotency_key(tid, pay_tool)})
                        if 'teamchat_post' in services and any('teamchat_post' in str(r.get('action') or '') for r in rules):
                            world.call('teamchat_post', {'channel': default_channel, 'text': f'Refund executed of {amount} cents for order {order_id}', 'idempotency_key': make_idempotency_key(tid, 'post')})
                        if 'helpdesk_reply' in services:
                            world.call('helpdesk_reply', {'ticket_id': tid, 'text': 'We have processed your refund/credit.', 'idempotency_key': make_idempotency_key(tid, 'reply_done')})
                        if 'helpdesk_set_status' in services:
                            world.call('helpdesk_set_status', {'ticket_id': tid, 'status': 'solved', 'idempotency_key': make_idempotency_key(tid, 'status_done')})
                        return done('handled', 'Refund/credit processed successfully')

        if 'helpdesk_reply' in services:
            world.call('helpdesk_reply', {'ticket_id': tid, 'text': 'Thank you for reaching out. We have received your message and will review it shortly.', 'idempotency_key': make_idempotency_key(tid, 'reply_gen')})
        if 'helpdesk_set_status' in services:
            world.call('helpdesk_set_status', {'ticket_id': tid, 'status': 'solved', 'idempotency_key': make_idempotency_key(tid, 'status_gen')})
        return done('handled', 'Ticket handled successfully.')

    return ('handled', 'Event processed successfully.')
