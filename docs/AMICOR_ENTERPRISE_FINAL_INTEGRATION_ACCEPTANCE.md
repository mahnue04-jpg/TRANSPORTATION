# AMICOR Enterprise final integration and security acceptance

Owner report for Saye and Sherita. This package does not authorize merge, deploy, credential rotation, password reset, LIVE payment execution, or automatic outreach.

Date: 2026-12-20. Times below are America/Chicago.

## Completed work

- PR #731: Growth owner browser login, CSRF on login/logout, payment-execution gate, Enterprise Growth ops counts on `main`.
- PR #732: Growth ops counts on the Render branch used by `amicor-health-isf-py`.
- MoneyMaker webhook verification now requires a Stripe-compatible HMAC, a 300-second replay window, and still rejects raw digests, stale signatures, and LIVE events when LIVE is not authorized.
- Duplicate webhook events remain idempotent in `process_webhook_event`.
- Growth default enterprise origin remains `https://amicor-health-isf-py.onrender.com`.
- Creative Studio PR #730 was not modified.

## CI

#731 head `c86a1a34` completed 14 checks with no failures, including MoneyMaker regression, commercial revenue regression, and Work and Revenue regression. #732 completed 4 checks with no failures. Bugbot did not run because the usage limit was reached; that check is neutral, not a failure.

## Security verification

Growth owner session tests cover:

- allowlisted Health ISF login without a Cursor identity header
- tenant bind that preserves existing records and isolates other tenants
- HttpOnly, SameSite=Lax, Secure cookies on HTTPS
- logout and expiration revoke the session
- login rate limit after repeated failures
- cross-site login and logout rejected
- payment execution disabled by default

Unauthenticated dashboard APIs remain 401.

## Two-host compatibility

| Host | Role | Live state at this checkpoint |
|---|---|---|
| `https://amicor-health-isf-py.onrender.com` | Working Growth S2S origin | Deploy `90c75a42` on `fix/creative-studio-restore-page-20261031`. Growth self-check linked. MoneyMaker route 404. |
| `https://amicor-health-isf.onrender.com` | Canonical MoneyMaker origin | Deploy `cc7db384` on `main`. MoneyMaker route exists and requires owner auth (401 unauthenticated). Growth S2S token is not configured. |

Do not change `NOVA_ENTERPRISE_API_BASE` until canonical Growth self-check succeeds. Binding the existing token onto the canonical host is an owner action and is not a rotation.

## Isolated TEST verification

- Growth suite: 80 passed.
- MoneyMaker suite: 19 passed after signature/replay coverage.
- Growth S2S suite: 12 passed.
- Commercial revenue / financial intelligence: passed after local document-parser dependencies were present. CI on #731 had already passed the commercial-revenue job before this follow-up.

Live read-only evidence, not a deployment claim:

- Growth ops linked and bidirectional.
- Genuine prospects 8, qualified buyers 7, queued follow-ups 8, two-hour runs 200.
- Last ops receipt observed: 2026-12-20 2:30 AM CT.
- Automatic outreach echo: false.

## Payment and outreach gates

- Growth `NOVA_GROWTH_PAYMENT_EXECUTION_AUTHORIZED` defaults off. Checkout creation is refused until separately authorized.
- Growth automatic outreach remains false.
- MoneyMaker LIVE charges remain blocked unless both LIVE authorization and LIVE charges flags are enabled. This run did not enable them.
- No LIVE payment, outreach send, or external customer action was started.

## Deployment order after owner approval

1. Review and, if approved, merge #732. Then deploy `fix/creative-studio-restore-page-20261031` to `amicor-health-isf-py` only if the owner wants the Growth ops panel on the live S2S host.
2. Review and, if approved, merge #731 into `main`.
3. Republish `nova-growth-pilot` from `main`. Confirm owner login, dashboard load, and that unauthenticated visitors still cannot read CRM data.
4. Leave Growth pointed at the Python origin. Confirm `/api/enterprise/nova-growth/self-check` remains `operations_linked` and `bidirectional`.
5. Only after a separate approval, bind the existing Growth S2S token onto the canonical host and require canonical self-check to pass before any origin change.

## Rollback

- `main` before #731: `cc7db38451e79e1d17ffd31f450bc33e6dddc292`
- Render branch before #732: `a4d0a4af63b61919b8f71257b0c2587a5fcbeed6`
- Live Python host at this checkpoint: `90c75a4251867cc9ca4dd61118e43c04782bd5ca`
- Rollback is a revert of the approved merge plus republish/redeploy of the previous commit. Do not rotate tokens as part of rollback.

## Environment dependencies

Growth App Secrets already bound, names only:

- `NOVA_GROWTH_OWNER_EMAIL_ALLOWLIST`
- `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN`
- `NOVA_ENTERPRISE_API_BASE`
- `CRON_SECRET`
- Stripe TEST/LIVE secrets already present; LIVE execution stays separately gated

MoneyMaker webhook verification requires `STRIPE_MONEYMAKER_WEBHOOK_SECRET` or `STRIPE_WEBHOOK_SECRET`, and `stripe` from `backend/requirements.txt`.

## Post-deployment acceptance tests

1. Open Growth in a normal desktop and mobile browser. Confirm the sign-in form and that CRM data is absent before login.
2. Sign in with the existing allowlisted owner email and current Health ISF password. Do not reset the password.
3. Refresh the dashboard. Confirm tenant records, two-hour schedules, and Enterprise S2S fingerprint match.
4. Confirm checkout buttons do not start payment while payment execution is off.
5. On the Enterprise dashboard, confirm Growth counts come from the stored ops report and missing reports show unverified.
6. Confirm MoneyMaker remains owner-gated on the canonical host and LIVE settled revenue is not invented.
7. Confirm automatic outreach remains off.

## Remaining blockers and required approvals

- Owner merge approval for #731 and #732. This run did not merge.
- Owner republish of Growth and Render deploy of the Python host after those merges.
- Owner sign-in with the existing Health ISF password.
- Separate approval before binding the Growth S2S token onto the canonical host.
- Separate approval before any LIVE payment execution or outreach delivery.
- MoneyMaker is not on the live Growth S2S host, and the canonical host does not yet have the Growth S2S token.

## Resource use

No additional paid services, seats, or credential changes. Local test dependencies already listed in the repository were installed only to run the existing suites.
