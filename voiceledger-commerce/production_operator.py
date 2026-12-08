"""Private operator commands for a dedicated production VoiceLedger deployment."""
import argparse
from getpass import getpass
import os
from pathlib import Path
import sqlite3
import sys

from flow import CheckoutError
from production_fulfillment import ProductionFulfillment
from production_runtime import LiveD1, ProductionSettings
from sandbox_policy import PolicyError


def migrate(settings):
    if os.getenv("VL_PROD_NEW_SALES") == "enabled":
        raise CheckoutError("Close new production sales before applying the schema.")
    query = LiveD1(settings)
    pending = ""
    for line in Path(__file__).with_name("production-schema.sql").read_text().splitlines(keepends=True):
        pending += line
        if sqlite3.complete_statement(pending):
            query(pending, [])
            pending = ""
    if pending.strip():
        raise CheckoutError("Incomplete production schema.")
    query("SELECT order_id FROM vl_live_orders LIMIT 0", [])
    print("Dedicated production fulfillment schema verified.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate")
    recovery = commands.add_parser("recover")
    recovery.add_argument("session_id")
    recovery.add_argument("case_reference")
    args = parser.parse_args()
    try:
        settings = ProductionSettings.from_env()
        if args.command == "migrate":
            migrate(settings)
            return 0
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            raise CheckoutError("A private interactive terminal is required for recovery.")
        email = getpass("Independently verified purchase email: ")
        if input("Confirmed control of the customer’s email and the required purchase review? Type VERIFIED: ") != "VERIFIED":
            raise CheckoutError("Recovery review was not confirmed.")
        code = ProductionFulfillment(settings).replace_recovery(args.session_id, email, args.case_reference)
        print("Replacement recovery code (shown once):", code)
    except (CheckoutError, PolicyError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
