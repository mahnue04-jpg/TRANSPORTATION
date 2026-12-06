# Customer acceptance — VoiceLedger Pro (private delivery)

Commercial sale: **BLOCKED**. This is the acceptance checklist for a future paid
private ZIP delivery. It uses synthetic evaluation packages until the owner
enables TEST/live checkout.

## What the customer receives

1. Private, versioned ZIP identified by SHA-256 and size in `delivery_manifest.py`
   (VoiceLedger Pro `1.7.0-rc.1`).
2. Single-use / capped download token (default cap 3; TTL documented in manifest).
3. Customer docs: license, privacy, support, refund policy drafts under
   `CUSTOMER-*.md` plus the evaluation `CUSTOMER-MANUAL.md` inside the offline package.

## Customer install steps (after a fulfilled TEST purchase)

1. Open the private download link from the fulfillment email/outbox (never a public bucket URL).
2. Verify the ZIP SHA-256 against the purchase entitlement / support page checksum.
3. Extract the entire archive to a private folder.
4. Serve locally on a stable port/profile (see package `README.txt`), e.g.
   `python -m http.server 8765 --bind 127.0.0.1` then open `http://127.0.0.1:8765/`.
5. Complete Settings (business name). Create one income, one expense, one mileage entry.
6. Export a JSON backup. Confirm restore on the same origin/profile.

## Speech / multilingual acceptance

- English financial parsing after review/save is the verified path.
- The other 14 catalog languages identify microphone language only; type and confirm amounts.
- Microphone availability depends on browser/OS; keyboard entry is always acceptable.

## Recovery / refund

- Exhausted or lost tokens: owner/operator recovery review (`recovery.py`) — customer
  never receives raw D1 credentials.
- Voluntary refund within 14 days revokes later downloads; disputes/chargebacks revoke anytime.
- Cross-account tokens must fail closed.

## Pass criteria (customer)

- Package opens offline; ledger saves locally; backup/restore works.
- Download beyond cap or after revoke fails.
- No bank connection, no cloud ledger sync, no surprise live charges.

## Out of scope for this document

Hosted credential binding, production deploy, live Stripe keys, public purchase buttons.
