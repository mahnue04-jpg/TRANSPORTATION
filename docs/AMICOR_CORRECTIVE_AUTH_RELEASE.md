# AMICOR corrective authentication and production configuration release

This release is prepared from canonical production commit `a27616fd693994a170551c2ceda74f813202c142`. It is not merged and not deployed. Receptionist restoration stays a separate package.

## What this release changes

- Commercial Revenue and MoneyMaker pages read the existing Workspace session.
- Those pages load `/static/ux/sessionManager.js` and use its runtime-host check, refresh, and logout.
- Authentication requires both `amicor_session` and `amicor_identity`.
- An identity object alone is not treated as a session.
- A stored `runtimeHost` on the session, identity, or runtime marker must match the current host.
- Expired sessions, missing tokens, non-JWT tokens, and expired JWT access tokens are rejected by the page before a Bearer header is sent.
- An expired access token is refreshed through the Workspace session manager. Concurrent refreshes share one request. A replacement `refresh_token` from the authentication API is stored.
- Logout invalidates an in-flight refresh, so that refresh cannot write the session back.
- MoneyMaker webhook verification reads only `STRIPE_MONEYMAKER_WEBHOOK_SECRET`.
- The Connect secret `STRIPE_WEBHOOK_SECRET` cannot authenticate MoneyMaker webhook events.

Owner accounts, passwords, role grants, and backend login are unchanged.

## Workspace session structure

Verified from `backend/static/ux/sessionManager.js` and the Workspace login flow:

`amicor_session`:

- `id`: session identifier such as `sess_...`
- `expiresAt`: millisecond timestamp, 24 hours after the session is saved
- `runtimeHost`: host that created the session

`amicor_identity` after hydration:

- `userId`, `email`, `name`, `role`, `authorizedRoles`
- `organizationId`, `organizationName`
- `accessToken`: JWT access token
- `refreshToken`: opaque refresh token
- `tokenExpiresAt`, `createdAt`, `runtimeHost`

Login may first supply `access_token` and `refresh_token`. Hydration stores those as `accessToken` and `refreshToken`.

The JWT payload includes `sub`, `email`, `role`, `organization_id`, `auth_version`, and `exp`. The page checks structure and expiry only. The API verifies the signature, account, and owner role.

## Growth LIVE authorization echo

Observed again on the Python origin while this release was prepared:

- Health ISF service flag `stripe_live_authorized`: false
- Enterprise grant `enterprise_grants_growth_stripe_live`: false
- Growth ops echo `stripe_live_authorized`: true
- Automatic outreach echo: false

Health ISF copies the Growth ops snapshot. It does not grant LIVE charges from that echo. This release does not change Growth secrets, Enterprise grants, or MoneyMaker LIVE flags. No LIVE checkout was started.

## Rollback evidence

- Canonical production baseline to restore: `a27616fd693994a170551c2ceda74f813202c142` on `amicor-health-isf`
- Previous corrective commit, not deployed: `cc0364f0114c6c151bf21c35788e968dc87a631a`
- Python origin must stay on `90c75a4251867cc9ca4dd61118e43c04782bd5ca`
- Do not deploy `amicor-health-isf-py`
- Older canonical checkpoint `ec23b5014fb3b55b0d2a11d67d2edb48d375f4ad` remains the previous production checkpoint, not the rollback target for this release

## Render configuration, names only

Do not paste secret values into chat, tickets, or this repository.

Canonical service `amicor-health-isf` still needs owner binding of existing values:

- `NOVA_GROWTH_ENTERPRISE_SERVICE_TOKEN`: copy the value already used by `amicor-health-isf-py`. Do not rotate it.
- `MONEYMAKER_CRON_SECRET`: bind the existing scheduler secret. Do not invent a replacement unless the current secret cannot be recovered.
- `STRIPE_MONEYMAKER_WEBHOOK_SECRET`: bind only the signing secret of the dedicated MoneyMaker TEST webhook.
- Keep `MONEYMAKER_STRIPE_LIVE_AUTHORIZED`, `MONEYMAKER_STRIPE_LIVE_CHARGES_ENABLED`, and `MONEYMAKER_WORKER_ENABLED` false.
- Leave `MONEYMAKER_STRIPE_TEST_API` false until the owner separately authorizes Stripe TEST API checkout.
- Do not set MoneyMaker verification to `STRIPE_WEBHOOK_SECRET`.

Python origin bindings stay as they are.

## Stripe TEST webhook instructions

Use the existing AMICOR Nova test account. Do not create a LIVE webhook.

Create one new TEST endpoint only:

- URL: `https://amicor-health-isf.onrender.com/api/nova/moneymaker/webhook`
- Events: `checkout.session.completed`, `checkout.session.async_payment_succeeded`, `charge.refunded`
- Store the endpoint signing secret only in Render as `STRIPE_MONEYMAKER_WEBHOOK_SECRET`

Do not edit or disable these existing TEST endpoints:

- Growth: `https://nova-growth-pilot.apps.grok.bot/api/checkout/webhook`
- VoiceLedger fulfillment and validation webhooks
- Operations sandbox webhooks under `/api/marketing/nova-agent/stripe/webhook`

## Owner actions before production use

1. Review this branch. Do not merge or deploy until Saye and Sherita authorize that release.
2. Sign in with the existing owner password. Do not reset passwords for this release.
3. After an authorized canonical deploy, bind the named secrets and create the MoneyMaker TEST webhook.
4. Then verify signed-in checkout, revenue lanes, fulfillment, refunds, scheduling, both Enterprise dashboards, and the seven-agent board.
5. Keep Receptionist restoration on its own approval.
