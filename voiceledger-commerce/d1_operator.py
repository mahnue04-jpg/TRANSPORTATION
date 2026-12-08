"""Private terminal only. Apply reviewed TEST schema or reissue private purchase access.

Never run via public HTTP route. No real Stripe transactions or email.
"""
import argparse
import os
import sqlite3
import sys
from pathlib import Path
from getpass import getpass
from flow import Settings, CheckoutError
from staging_runtime import cloud_delivery_status, d1_query, DeliveryError
from d1_commerce import D1Commerce

def migration_statements():
    sql=(Path(__file__).parent/"d1-commerce-schema.sql").read_text()
    buf=""
    for line in sql.splitlines(keepends=True):
        buf+=line
        if sqlite3.complete_statement(buf):
            yield buf
            buf=""
    if buf.strip(): raise CheckoutError("Incomplete migration.")

def migrate():
    if os.getenv("VL_CHECKOUT_MODE")!="disabled" or cloud_delivery_status()!="ready":
        raise CheckoutError("Migration requires disabled checkout and private delivery binding.")
    # Verify the existing entitlement schema without modifying unrelated tables.
    d1_query("SELECT entitlement_id,sku,session_id,email,version,purchased_at,support_until,refund_until,state,token_hash FROM entitlements LIMIT 0")
    for statement in migration_statements():
        d1_query(statement)
    print("VoiceLedger TEST migration complete. Checkout remains disabled.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    sub.add_parser("migrate")
    for action in ("handoff", "recover-customer"):
        command = sub.add_parser(action)
        command.add_argument("session_id")
        command.add_argument("review_reference")
    args=parser.parse_args()
    try:
        if args.cmd=="migrate":
            migrate()
        else:
            if not sys.stdin.isatty() or not sys.stdout.isatty():
                raise CheckoutError("Private interactive terminal required.")
            if os.getenv("VL_STORAGE_BACKEND")!="d1":
                raise CheckoutError("D1 backend required.")
            store=D1Commerce(Settings.from_env())
            email=getpass("Independently verified TEST customer email: ")
            if input("Confirmed no refund/dispute and private identity review? Type VERIFIED: ")!="VERIFIED":
                raise CheckoutError("Review not confirmed.")
            if args.cmd == "recover-customer":
                code = store.recover_customer_access(args.session_id, email, args.review_reference)
                print("Replacement TEST recovery code (shown once):", code)
            else:
                token = store.private_handoff(args.session_id, email, args.review_reference)
                print("Private TEST token (shown once):", token)
    except (CheckoutError,DeliveryError) as exc:
        print(str(exc),file=sys.stderr)
        return 1
    return 0
if __name__=="__main__":
    raise SystemExit(main())
