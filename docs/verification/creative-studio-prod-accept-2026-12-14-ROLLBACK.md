# Creative Studio production deploy — rollback

**Candidate branch:** `fix/creative-studio-restore-page-20261031`  
**Candidate tip (pre-fix commit):** `57b623e7`  
**Prior verified live echo SHA (Growth ops):** `b78a49cff5ed`  
**Documented previous verified live commit:** `e367e7ef`  
**Service:** `amicor-health-isf` / `amicor-health-isf-py` (`srv-d8v1bl1kh4rs73d54lh0`)  
**Auto-deploy:** disabled (Manual Deploy only)

## Before deploy

1. Record current live `/api/health` version and Growth self-check `deploy_sha_short`.
2. Confirm durable Genova media still returns HTTP 200.
3. Do **not** retarget the service to `main` or merge draft PR #413.

## Rollback (Manual Deploy)

1. Render → Saye’s workspace → `amicor-health-isf` → Manual Deploy.
2. Redeploy the last known-good commit (`e367e7ef` or the pre-deploy live SHA recorded above).
3. Keep branch `fix/creative-studio-restore-page-20261031` unchanged on GitHub; only change the deployed commit.
4. Verify `/api/health`, `/nova/creative`, `/nova/creative/`, Growth self-check, and Genova media URL.

## Do not

- Rotate tokens
- Change Stripe LIVE keys
- Run destructive DB resets
- Switch the Render service branch to `main`
- Publish rebrand PRs (#692 / #694) without trademark clearance
