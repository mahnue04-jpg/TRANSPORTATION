# Final deployment verification — `2c3851dd`

**Commit:** `2c3851ddefbc400cc0c07b307eedd8e25223c546`  
**Branch:** `fix/creative-studio-restore-page-20261031`  
**Method:** Existing CI command mirrors only (no paid providers, no token rotation, no new infrastructure).  
**Evidence directory:** `/opt/cursor/artifacts/prod-deploy-verify-2c3851dd/`

## Exact commands run

Pin:

```bash
git checkout fix/creative-studio-restore-page-20261031
git reset --hard 2c3851ddefbc400cc0c07b307eedd8e25223c546
git rev-parse HEAD   # must equal 2c3851ddefbc400cc0c07b307eedd8e25223c546
```

Shared env (matches CI; live Stripe/paid off):

```bash
export TESTING=true
export HEALTH_ISF_STRIPE_ENABLED=false
export NOVA_STRIPE_LIVE_ENABLED=false
export SECRET_KEY=ci-only-placeholder
export JWT_SECRET=ci-only-placeholder
export AMICOR_RESTRICT_SEED_ACCOUNTS=false
unset SAM_GOV_API_KEY OPENAI_API_KEY STRIPE_SECRET_KEY STRIPE_API_KEY \
  HEALTH_ISF_STRIPE_SECRET_KEY NOVA_STRIPE_SECRET_KEY ANTHROPIC_API_KEY
```

### A — Creative Studio client (workflow: `creative-studio-restore-validation.yml`)

```bash
cd backend
node --check static/nova-creative/creative.js
python3 - <<'PY'
from pathlib import Path
js = Path("static/nova-creative/creative.js").read_text()
html = Path("static/nova-creative/index.html").read_text()
assert len(js) > 50000
for required in ("function boot(", "function refreshProjects(", "function refreshAssets(",
                 "function setSignedIn(", "ensureActiveCommercialProject",
                 "syncPresenterScriptBeforeRender"):
    assert required in js
assert "creative.js" in html and "<main" in html and "</html>" in html
print("client integrity OK")
PY
```

**Result:** EXIT 0 — client integrity OK; active-project markers present.  
**Log:** `01-creative-client.txt`

### B — Creative Studio + narration regression (workflow creative steps + production integration tests)

```bash
cd backend
export DATABASE_URL=sqlite:///./test_nova_creative_ci.db
python3 -m pytest -q \
  tests/test_nova_creative_studio.py \
  tests/test_nova_creative_scene_jobs.py \
  tests/test_nova_creative_issue_344.py \
  tests/test_nova_creative_offline_commercial.py \
  tests/test_presenter_media.py \
  tests/test_nova_creative_walking_script_precedence.py \
  tests/test_nova_creative_narration_pipeline.py \
  tests/test_nova_creative_issue_351.py::test_thirty_second_walking_commercial_and_green_license
node --test static/nova-creative/creative-jobs.test.cjs
```

**Result:** `109 passed, 1 skipped` + node jobs `9 pass / 0 fail` — EXIT 0.  
**Log:** `02-creative-studio-pytest.txt`

### C — Payment controls (workflow: Stripe step in `render-backend-diagnostic.yml`)

```bash
cd backend
export DATABASE_URL=sqlite:///./test_nova_stripe_ci.db
python3 -m pytest tests/test_nova_stripe_subscriptions_phase1.py -q
```

**Result:** `10 passed` — EXIT 0. Live Stripe remained disabled.  
**Log:** `03-stripe-payment-controls.txt`

### D — Growth Agent + Enterprise connectivity

```bash
cd backend
export DATABASE_URL=sqlite:///./test_nova_growth_enterprise_ci.db
python3 -m pytest -q \
  tests/test_nova_growth_enterprise_s2s.py \
  tests/test_nova_creative_director_growth_plan.py \
  tests/test_nova_revenue_intent_status.py \
  tests/test_nova_core.py \
  tests/test_nova_workspace.py \
  tests/test_nova_business.py
```

**Result:** `65 passed` — EXIT 0.  
**Log:** `04-growth-enterprise.txt`

### E — Authentication (workflow: Ask Nova auth steps in `render-backend-diagnostic.yml`)

```bash
cd backend
node --test ../scripts/tests/nova-today-auth.test.cjs
NOVA_AUTH_TEST_PAGE=nova-home node --test ../scripts/tests/nova-today-auth.test.cjs
NOVA_AUTH_TEST_PAGE=nova-government node --test ../scripts/tests/nova-today-auth.test.cjs
node ../scripts/tests/nova-auth-rendered.cjs
```

**Result:** all EXIT 0; rendered auth pages pass signed-in/out for home/today/government.  
**Log:** `05-authentication.txt`

### F — Backend diagnostic import + health probe

```bash
cd backend
python3 -c "import app.main; print('app import ok')"
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8011 &
curl -sS http://127.0.0.1:8011/api/health/live
curl -sS http://127.0.0.1:8011/api/health/readiness
```

**Result:** import OK; `/api/health/live` **200**.  
`/api/health/readiness` **503** on this offline sqlite mirror only (`production_database: DATABASE_URL uses SQLite`) — expected. CI/Render use Postgres.  
**Log:** `06-backend-diagnostic-readiness.txt`

### G — Work & Revenue qualification (workflow: `work-revenue-regression.yml` qualification job)

```bash
cd backend
for test_file in \
  tests/test_nova_qualification_claim_scope.py \
  tests/test_nova_capability_first_discovery.py \
  tests/test_nova_live_opportunity_qualification.py \
  tests/test_nova_multi_source_discovery.py \
  tests/test_nova_work_revenue_live_discovery_flag_bridge.py
do
  rm -f test_nova_qualification_ci.db*
  DATABASE_URL=sqlite:///./test_nova_qualification_ci.db \
    python3 -m pytest "$test_file" -q --tb=line
done
```

**Result:** `QUALIFICATION_FILES_RAN=5 QUALIFICATION_FILES_FAILED=0` — EXIT 0.  
**Log:** `07-work-revenue-qualification.txt`

## Coverage map

| Area | Evidence | Status |
|---|---|---|
| Creative Studio + narration/active-project | A, B | PASS |
| Growth Agent / Enterprise S2S | D | PASS |
| Authentication | E | PASS |
| Payment controls (Stripe live off + billing regression) | C | PASS |
| Backend diagnostic import/live health | F | PASS (readiness sqlite block expected offline) |
| Work & Revenue qualification | G | PASS |

## Authorization recommendation

**AUTHORIZED for Mrs. Amicor Render Manual Deploy** of branch `fix/creative-studio-restore-page-20261031` at commit:

`2c3851ddefbc400cc0c07b307eedd8e25223c546`

Do **not** deploy `main`. No additional spending or paid generation was used in this verification.
