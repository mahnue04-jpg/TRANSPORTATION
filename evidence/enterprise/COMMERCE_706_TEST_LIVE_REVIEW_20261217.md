# Commerce draft PR #706 — TEST vs LIVE review — 2026-12-17

**PR:** https://github.com/mahnue04-jpg/TRANSPORTATION/pull/706  
**Head tip:** `70694fc7` on `cursor/commerce-softfail-onto-growth-pin-3703`  
**Base:** Growth package pin (not `main`) — **keep draft; do not merge to main**

## Findings

1. **Stripe mode:** Prior evidence records MCP Amicor Nova as **TEST** (`livemode=false`). LIVE credentials are unbound secrets and must not be used without owner authorization.
2. **Revenue evidence module** (`commerce_growth_revenue_evidence.py`): requires `livemode`, `settled`, and `external_customer_confirmed` all true before counting candidates; `verified_revenue_cents` remains `None` until provider authentication is performed. Unpaid/demo are not certified as revenue.
3. **Soft-fail design:** SAM/commerce degrade paths are intended so one provider failure does not disable the Enterprise host tick.
4. **This repair package** adds `classify_financial_rows()` in `enterprise_agent_report_contract.py` so TEST activity, unpaid checkouts, and demo rows never set `counts_as_revenue` without settled LIVE cents.

## Explicit non-actions (owner restrictions)

- No charges enabled
- No LIVE Stripe calls
- No external submissions / outreach
- No Manual Deploy of #706 tip in this session
- No fabricated customer or revenue claims

## Regression coverage added (PR #717 tip+)

`test_nova_enterprise_agent_report_contract.py::test_test_and_unpaid_never_count_as_revenue`

## Owner readiness

#706 remains a **tip-only HQ package pointer**. Use only after owner Manual Deploy of Growth pin + commerce tip per project store deploy docs. Financial dashboard consumers must use contract `financial_activity.counts_as_revenue` (LIVE settled only).
