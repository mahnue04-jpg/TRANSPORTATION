"""Explicitly allowlisted, read-only reconciliation of fully refunded TEST events.

Only used while checkout is disabled. Never creates orders, entitlements or sends email.
"""
import json
import os
import re
from urllib.request import Request, urlopen
from flow import CheckoutError, validate_webhook
from sandbox_policy import BASE_CENTS
from staging_runtime import d1_query, _d1_rows


def _stripe_read(path):
    key = os.getenv('VL_STRIPE_TEST_SECRET', '')
    if not key.startswith('sk_test_') or len(key) < 12:
        raise CheckoutError('TEST Stripe credentials required.')
    try:
        with urlopen(Request('https://api.stripe.com/v1/' + path, headers={'Authorization': 'Bearer ' + key}), timeout=10) as response:
            result = json.loads(response.read(512 * 1024))
        if not isinstance(result, dict):
            raise ValueError()
        return result
    except Exception:
        raise CheckoutError('TEST reconciliation unavailable.') from None


def reconcile(raw, signature, *, read=None, query=None, now=None):
    if os.getenv('VL_CHECKOUT_MODE') != 'disabled':
        raise CheckoutError('Recovery requires disabled checkout.')
    secret = os.getenv('VL_STRIPE_WEBHOOK_SECRET', '')
    if not secret.startswith('whsec_') or len(secret) < 12:
        raise CheckoutError('TEST signing credentials required.')
    allowed = {}
    for pair in os.getenv('VL_REFUNDED_EVENT_RECOVERY', '').split(','):
        event_id, sep, sid = pair.partition(':')
        if not sep or not re.fullmatch(r'evt_[A-Za-z0-9]+', event_id) or not re.fullmatch(r'cs_test_[A-Za-z0-9]+', sid):
            raise CheckoutError('Recovery allowlist invalid.')
        allowed[event_id] = sid
    event = validate_webhook(raw, signature, secret, now=now)
    sid = allowed.get(event['id'])
    obj = (event.get('data') or {}).get('object') or {}
    if not sid or event.get('type') not in ('checkout.session.completed','checkout.session.async_payment_succeeded') or obj.get('id') != sid:
        raise CheckoutError('Event not allowlisted for refunded recovery.')
    read = read or _stripe_read
    query = query or d1_query
    session = read('checkout/sessions/' + sid)
    meta = session.get('metadata') or {}
    pi = session.get('payment_intent')
    details = session.get('total_details')
    tax = details.get('amount_tax') if isinstance(details, dict) else None
    total = session.get('amount_total')
    if session.get('id') != sid or session.get('livemode') is not False or session.get('payment_status') != 'paid' or meta.get('sku') != 'voiceledger_pro' or session.get('currency') != 'usd' or session.get('amount_subtotal') != BASE_CENTS or type(tax) is not int or tax < 0 or total != BASE_CENTS + tax or not isinstance(pi, str) or not re.fullmatch(r'pi_[A-Za-z0-9]+',pi):
        raise CheckoutError('TEST session reconciliation mismatch.')
    intent = read('payment_intents/' + pi)
    charge_id = intent.get('latest_charge')
    if intent.get('id') != pi or intent.get('livemode') is not False or intent.get('status') != 'succeeded' or intent.get('amount_received') != total or not isinstance(charge_id,str) or not re.fullmatch(r'ch_[A-Za-z0-9]+',charge_id):
        raise CheckoutError('TEST payment reconciliation mismatch.')
    charge = read('charges/' + charge_id)
    if charge.get('id') != charge_id or charge.get('livemode') is not False or charge.get('payment_intent') != pi or charge.get('paid') is not True or charge.get('refunded') is not True or charge.get('amount_refunded') != total or charge.get('amount') != total or charge.get('disputed') is not False:
        raise CheckoutError('Payment is not a fully refunded TEST charge.')
    for table in ('entitlements','vl_test_orders'):
        try:
            result = query('SELECT session_id FROM ' + table + ' WHERE session_id=?', [sid])
            if not result.get('success') or not result.get('result') or result['result'][0].get('success') is False or _d1_rows(result):
                raise ValueError()
        except Exception:
            raise CheckoutError('Existing or unverifiable order requires operator review.') from None
    return 'refunded_no_fulfillment'
