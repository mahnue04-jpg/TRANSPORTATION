# Customer acceptance — VoiceLedger Pro (private delivery)

Commercial sale: **BLOCKED**. This is the acceptance checklist for a future paid
private ZIP delivery. It uses synthetic evaluation packages until the owner
enables TEST/live checkout.

## What the customer receives

1. Private, versioned ZIP identified by SHA-256 and size in `delivery_manifest.py`
   (VoiceLedger Pro `1.7.0-rc.1`).
2. Access to the purchased version and license record from the purchase portal.
   The default download allowance is three per grant.
3. The private commercial candidate includes the customer manual, license, privacy,
   support and refund terms, a version record, and a file checksum manifest.

## Customer install steps (after a fulfilled TEST purchase)

1. Open the customer confirmation page after payment. Use the saved recovery
   code on the recovery page when reopening from a different browser.
2. Verify the archive against the SHA-256 published for its package manifest.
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

- For lost recovery codes or exhausted downloads, follow the private purchase
  review in `CUSTOMER-SUPPORT.md` and issue a replacement customer code.
- Voluntary refund within 14 days revokes later downloads; disputes/chargebacks revoke anytime.
- Cross-account tokens must fail closed.

## Pass criteria (customer)

- Package opens offline; ledger saves locally; backup/restore works.
- Download beyond cap or after revoke fails.
- No bank connection, no cloud ledger sync, no surprise live charges.

## Private commercial candidate build

Run from the repository root:

```sh
python scripts/build_voiceledger_evaluation_package.py --commercial-candidate --output /private/path/VoiceLedger-Pro-1.7.0-rc.1.zip
```

Verify two independent builds yield the same ZIP SHA-256. Extract the archive,
check each file against its included manifest, and run the browser acceptance
and release checks against the extracted local copy. The archive is for private
review. Keep the currently pinned TEST package separate from this candidate.

## Out of scope for this document

Hosted credential binding, production deploy, live Stripe keys, public purchase buttons.
