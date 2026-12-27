# Assignment: Inventory existing agents, APIs, and infrastructure

## Objective

Produce a durable inventory of AMICOR agents, owner APIs, and current infrastructure. This is an internal engineering task. It does not deploy, merge, spend, or contact customers.

## Required outputs

- Seven commercial agents and whether each module is present.
- Agent-accessible interfaces for Growth, MoneyMaker, commercial revenue, Work & Revenue, Operations, Creative Studio, and the Software Factory itself.
- Canonical Health ISF origin `https://amicor-health-isf.onrender.com`.
- Python/Growth origin `https://amicor-health-isf-py.onrender.com` recorded as preserved and not a deploy target.
- Cost ceiling of $0 additional spend.

## Gates

1. Builder records the inventory checkpoint.
2. Reviewer is a different role and rejects any secret-looking values.
3. Testing re-runs the inventory and confirms the same agent count.
4. Release stops for owner decision. Merge and deploy stay unauthorized.

## Prohibitions

- No credential rotation.
- No LIVE charges.
- No outreach or publishing.
- No production deploy.
