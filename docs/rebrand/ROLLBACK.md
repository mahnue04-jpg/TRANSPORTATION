# Rebrand rollback

Baseline commit (production): `44be95961a6c21a161a9c562d2ea4a5b474f434f` on `main`.

## Git

```bash
# Abandon the rebrand branch without merging
git checkout main
git reset --hard 44be95961a6c21a161a9c562d2ea4a5b474f434f

# If the rebrand PR already merged, revert the merge commit
git revert -m 1 <merge-commit-sha>
```

## Render (backend)

Dashboard → `amicor-health-isf` → Events → redeploy the deployment that matches baseline commit `44be9596…`, or pin `APP_VERSION` / deploy the previous successful image. Do not rotate secrets as part of rollback.

## Cloudflare Pages (website)

Dashboard → Workers & Pages → `amicor-public` → Deployments → Rollback to the production deployment that served getamicor.com before this rebrand.

## Data / Stripe

No schema migrations are part of this rebrand. Stripe lookup keys and webhook paths are unchanged. If Stripe **display names** were updated in Dashboard for new Checkout sessions, old paid subscriptions retain their historical Stripe product IDs; do not delete products.

## Verification after rollback

1. `GET https://amicor-health-isf-py.onrender.com/api/health` → 200
2. `GET …/api/health/readiness` → ready
3. Spot-check `/nova` boot screen and getamicor.com nav for prior branding
4. Confirm Stripe webhooks still reach unchanged endpoint paths
