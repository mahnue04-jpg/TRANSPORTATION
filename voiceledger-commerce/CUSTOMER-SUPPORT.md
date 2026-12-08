# VoiceLedger Pro support

**Status:** Owner-approved support terms for a future paid release. Commercial sale is blocked.

## What is included

A future purchase includes **12 months** of support and software updates, measured from the purchase time. Support covers installation of the purchased version, authenticated download recovery, and defects in that version.

After 12 months, new updates and support are not included. Access to the purchased version remains indefinite. A lost download can still be recovered for that version after AMICOR checks the purchase email and the entitlement, including after the support period ends.

## What is not included

Support does not include bookkeeping, tax filing, legal advice, or recovery of a ledger the customer did not export. AMICOR cannot reconstruct records that stayed only on the customer’s device.

There is no subscription. Support does not renew automatically and does not add a new charge.

## Contact

AMICOR HEALTH ISF LLC  
https://getamicor.com/contact  
https://getamicor.com

Do not send a delivery token in a public message. Minnesota sales-tax registration for a paid release is scheduled for January 1, 2027. Purchase buttons stay disabled.

## TEST support procedure

Have the requester provide the TEST order reference and purchase email privately. Establish control of the purchase email using an independent verification channel, record a unique private case reference, and confirm the order is eligible before reissuing access. A customer-supplied email address or Stripe session reference alone does not establish identity.

From an authenticated private operator environment with the existing VoiceLedger TEST credentials and D1 bindings, run:

```sh
python d1_operator.py recover-customer cs_test_EXAMPLE case_reference
```

The command checks the purchase against Stripe and displays the replacement code once. Share the code only through the verified private channel. The customer can enter it on the TEST recovery page. Issuing a replacement immediately retires the previous code and refreshes the download allowance for the original license and purchased version. A repeated case reference cannot issue another code. Refunds and disputes still revoke access.
