"""Operator-only TEST outbox list / fulfill / recover.

Never a public HTTP route. Never emails customers. Never uses live Stripe.
Requires VL_CHECKOUT_MODE=test and the same Settings as Commerce.

Commands:
  list                         — session fingerprints + outbox state (no tokens)
  fulfill <session_id>         — mark queued outbox delivered (optional --reveal-token)
  recover <session_id> <email> <review_ref> — rotate token after private review
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from flow import CheckoutError, Commerce, Settings
from recovery import recover_delivery


def _fingerprint(token: str | None) -> str | None:
    if not token:
        return None
    return hashlib.sha256(token.encode()).hexdigest()[:12]


def list_outbox(store: Commerce) -> list[dict]:
    with store.db() as db:
        rows = db.execute(
            """
            SELECT o.session_id, o.email, o.state AS order_state, o.paid_at,
                   d.state AS outbox_state, d.token, d.created_at AS outbox_created_at,
                   e.download_count, e.expires_at
            FROM orders o
            LEFT JOIN delivery_outbox d ON d.session_id = o.session_id
            LEFT JOIN entitlements e ON e.session_id = o.session_id
            ORDER BY COALESCE(d.created_at, o.paid_at, 0) DESC
            """
        ).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        token = item.pop("token", None)
        item["token_fingerprint"] = _fingerprint(token)
        item["needs_operator_recovery"] = item.get("outbox_state") == "needs_operator_recovery" or (
            item.get("outbox_state") == "queued" and not token
        )
        item["email_domain"] = (item.get("email") or "").split("@")[-1] if item.get("email") else None
        # Never dump full email in default list — show local-part length + domain only.
        if item.get("email"):
            local = item["email"].split("@")[0]
            item["email_hint"] = f"{local[:2]}***@{item['email_domain']}"
            del item["email"]
        out.append(item)
    return out


def fulfill(store: Commerce, session_id: str, *, reveal_token: bool = False) -> dict:
    with store.db() as db:
        row = db.execute(
            "SELECT session_id, email, token, state FROM delivery_outbox WHERE session_id=?",
            (session_id,),
        ).fetchone()
        order = db.execute("SELECT state FROM orders WHERE session_id=?", (session_id,)).fetchone()
    if not order:
        raise CheckoutError("Unknown test order.")
    if order["state"] == "revoked":
        raise CheckoutError("Order is not deliverable.")
    if not row:
        raise CheckoutError("No outbox row for session.")
    if row["state"] == "needs_operator_recovery" or not row["token"]:
        raise CheckoutError("Outbox needs operator recovery before fulfill.")
    if row["state"] not in ("queued", "delivered"):
        raise CheckoutError(f"Outbox state {row['state']} cannot be fulfilled.")
    with store.db() as db:
        db.execute(
            "UPDATE delivery_outbox SET state='delivered' WHERE session_id=? AND state='queued'",
            (session_id,),
        )
        db.commit()
    result = {
        "session_id": session_id,
        "outbox_state": "delivered",
        "download_path": f"/api/voiceledger/download/{{token}}",
        "token_fingerprint": _fingerprint(row["token"]),
        "note": "Private operator handoff only. Do not paste tokens into chat or tickets.",
    }
    if reveal_token:
        result["token"] = row["token"]
        result["download_url_path"] = f"/api/voiceledger/download/{row['token']}"
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="VoiceLedger TEST operator outbox (no live payments)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="List outbox fingerprints without tokens")
    fulfill_p = sub.add_parser("fulfill", help="Mark queued outbox delivered")
    fulfill_p.add_argument("session_id")
    fulfill_p.add_argument(
        "--reveal-token",
        action="store_true",
        help="Print one-time download token (private terminal only)",
    )
    recover_p = sub.add_parser("recover", help="Rotate token after private identity review")
    recover_p.add_argument("session_id")
    recover_p.add_argument("email")
    recover_p.add_argument("review_reference")
    args = parser.parse_args(argv)

    try:
        store = Commerce(Settings.from_env())
    except CheckoutError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        return 2

    try:
        if args.cmd == "list":
            payload = {"ok": True, "outbox": list_outbox(store)}
        elif args.cmd == "fulfill":
            payload = {"ok": True, "fulfill": fulfill(store, args.session_id, reveal_token=args.reveal_token)}
        else:
            outcome = recover_delivery(
                store,
                args.session_id,
                args.email,
                review_reference=args.review_reference,
            )
            payload = {"ok": True, "recover": outcome, "session_id": args.session_id}
    except CheckoutError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1

    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
