# Commerce & Revenue staging scheduler acceptance

Status: deployment pending. This document does not authorize spending, deployment, or external actions.

## Runtime
Use a separately authorized staging runtime with the repository revision under review.
Install the application's approved dependencies including psycopg 3.
From backend, invoke:
```sh
python -m app.core.nova.commerce_growth_scheduler
```
Proposed host cron expression: `0 */2 * * *` (UTC). Configure only after approval and verification of hosting costs.
A manual invocation does not prove scheduled execution.

## Configuration
Set APP_ENV and AMICOR_ENVIRONMENT to staging.
Set NOVA_COMMERCE_GROWTH_STORAGE=postgres.
Provide dedicated staging database identity through NOVA_COMMERCE_GROWTH_POSTGRES_HOST,
NOVA_COMMERCE_GROWTH_POSTGRES_DATABASE, NOVA_COMMERCE_GROWTH_POSTGRES_USER,
and secret NOVA_COMMERCE_GROWTH_POSTGRES_DSN with sslmode=verify-full.
Database and user names must start with nova_commerce_staging.
Do not reuse production DATABASE_URL. Provision staging schemas separately under change control.
Set NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED=true only after target identity and permissions are audited.
Bind NOVA_COMMERCE_GROWTH_OWNER_ORG and NOVA_COMMERCE_GROWTH_OWNER_USER_ID to the authorized owner scope.
Never print credentials or the full environment.

## Activation order
1. Confirm dedicated storage, approved budget, restricted database role, and required dependencies.
2. Verify disabled defaults and owner isolation before activation.
3. Enable NOVA_COMMERCE_GROWTH_WORKER_ENABLED and NOVA_COMMERCE_GROWTH_SCHEDULER_ENABLED for staging only.
4. For website monitoring enable NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED and NOVA_COMMERCE_GROWTH_PUBLIC_FETCH_ENABLED.
5. For SAM discovery bind NOVA_COMMERCE_GROWTH_SAM_API_KEY as a secret, then enable NOVA_COMMERCE_GROWTH_SAM_ENABLED and NOVA_COMMERCE_GROWTH_SAM_LIVE_FETCH_ENABLED only after approved API access and limits are confirmed.
6. Run controlled checks, then enable the external scheduler.

## Acceptance evidence
Capture two consecutive actual host-triggered runs in distinct two-hour UTC periods.
Confirm persistent scoped run records, expected jobs, no failures and duplicate suppression for repeated same-period calls.
Confirm actual source mode and notice records. A successful empty source response is not proof of finding a contract.
SAM notices remain unverified until official eligibility, fees, deadlines and capability fit are established.
The Central Intelligence summary route now supports PostgreSQL with separate reader credentials. Hosted integration remains required.
SWIFT, UNGM, direct customer discovery and automated qualification are not completed by this scheduler.
No external application, outreach, purchase or payment is authorized.

## Stop and rollback
Disable the external schedule and NOVA_COMMERCE_GROWTH_SCHEDULER_ENABLED, then disable individual source flags.
Preserve the scoped ledger and review failure records. Do not modify other services.
A running job may not stop immediately when a flag is changed; confirm completion or termination with the host.
Do not automatically retry stuck RUNNING claims without a separate recovery design.

## Separate receptionist workstream
Growth/AI Receptionist remains a separate release. Keep live calling closed pending approved voice acceptance.
This scheduler release does not change telephone provisioning, customer subscriptions, or production calling.

## Owner reporting configuration
Set NOVA_COMMERCE_GROWTH_SUMMARY_STORAGE=postgres in the staging API runtime only.
Use separate restricted SELECT-only reader credentials via NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_HOST, DATABASE, USER, and DSN (each with the full NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_ prefix). Require sslmode=verify-full and an independently audited reader role. Set NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_CONFIRMED=true only after verification. Enable NOVA_COMMERCE_GROWTH_SUMMARY_ENABLED and NOVA_COMMERCE_GROWTH_PROCUREMENT_SUMMARY_ENABLED only in the owner staging API. Bind owner organization, email and user ID. Verify GET /api/nova/work/commerce-growth-summary and GET /api/nova/work/commerce-procurement-inbox with an authorized session. Verify unauthorized access rejection and no database writes. Raw federal notices are not qualified leads. Do not reuse the worker credentials in the dashboard runtime. The separate hosted Central Intelligence repository is not automatically updated by this branch.

## Executable acceptance gates
From each separately configured staging runtime, run the appropriate command from backend:

    python -m app.core.nova.commerce_growth_deployment_preflight --role worker
    python -m app.core.nova.commerce_growth_deployment_preflight --role reader

Run only the applicable role command in each runtime. Require exit status zero and PASS before enabling the relevant service. The scheduler repeats its worker preflight for enabled assignments. Do not combine reader and worker secrets. Provisioning credentials are separate from both runtime roles; do not store them in scheduled or dashboard services. The worker requires SELECT, INSERT and UPDATE on the two dedicated tables; the reader requires SELECT only. Both require schema USAGE and must lack the checked destructive privileges. Review effective role memberships and grants separately; preflight is not a comprehensive privilege audit.

## Verified rehearsal versus hosted acceptance
The disposable PostgreSQL integration test exercises two distinct simulated two-hour periods, repeat suppression, four successful job records, fixture-only SAM records and owner isolation. This is CI evidence, not hosted activation. The owner HTTP procurement test verifies authorization, isolated reader configuration and sanitized failure handling. Hosted acceptance must still record the actual runtime revision, role-specific preflight results, source mode, host trigger timestamps and scoped report results. Do not mark live discovery verified from synthetic notices.

## Machine lead retrieval acceptance

The scheduler now includes lead_summary_review on each two-hour host tick. This is aggregate inquiry review, not unique buyer qualification or automatic outreach. The same historical inquiries can appear in multiple snapshots; never sum observations across ticks as new leads.

Before activation:
- Review and deploy the approved website revision with the commercial endpoint disabled. Confirm the existing owner inbox remains unchanged.
- The fixed staging route is https://getamicor.com/api/commercial-lead-summary-staging. It uses the existing public hostname but must read only a dedicated synthetic KV namespace bound as NOVA_COMMERCIAL_STAGING_LEADS. Verify namespace IDs independently; a different binding name alone does not establish isolation. Never bind production AMICOR_LEADS under that staging name.
- In the website runtime set NOVA_COMMERCIAL_LEAD_DATA_MODE=staging and keep NOVA_COMMERCIAL_LEAD_READ_ENABLED=false. Use a dedicated randomly generated 32-byte secret encoded as 64 lowercase hexadecimal characters under NOVA_COMMERCIAL_STAGING_READ_SECRET in both runtime secret stores. Do not reuse any live credential. Enable NOVA_COMMERCIAL_STAGING_READ_ENABLED only after the authorized deployment and edge access review. Never place real secrets in source, logs, chat, or dashboard output.
- In the worker set NOVA_COMMERCE_GROWTH_LEAD_DATA_MODE=staging and NOVA_COMMERCE_GROWTH_LEAD_LIVE_READ_ENABLED=false. Enable NOVA_COMMERCE_GROWTH_LEAD_SUMMARY_ENABLED, NOVA_COMMERCE_GROWTH_LEAD_MACHINE_FETCH_ENABLED and NOVA_COMMERCE_GROWTH_LEAD_STAGING_READ_ENABLED only after all acceptance gates pass.
- Confirm the returned mode is staging_machine_aggregate, using a known synthetic dataset. A response with the live envelope must fail. The live endpoint must remain disabled. Both routes share the website deployment; publishing the route requires separate owner-approved release and must not imply an isolated host or live access.
- Complete the worker and reader database preflights above. Confirm endpoint request limits and hosting quotas, and review how to restrict requests at the edge before enabling the interface.

Controlled acceptance requires rejection of missing/incorrect credentials and non-GET requests, a successful authorized aggregate response, no contact details or raw record keys, and explicit partial-coverage reporting. Confirm two actual host-triggered runs in different two-hour periods and repeat suppression within one period. Check the owner-scoped dashboard displays snapshots as inquiries held for review, not verified customers or revenue. The persistent ledger records aggregate counts, not source authentication provenance or product-level breakdowns; do not infer either from a successful ledger entry. Synthetic tests are not proof of live retrieval.

Rollback: stop host scheduling, disable the worker summary, machine-fetch, staging-read and live-read flags and both website read flags; revoke the dedicated staging credential, preserve existing records and verify the owner inbox still operates. No contact, customer payment, public activation or spending is authorized by this runbook.

### Disposable database regression evidence
The automated PostgreSQL staging lead test covers two simulated periods, repeated-period suppression, persisted held inquiry counts, separate reader reconstruction and owner isolation. Its source is injected synthetic data and its database role is a disposable CI provisioning role. Hosted authentication, effective least-privilege runtime roles, namespace isolation, independently triggered executions and real customer demand remain unverified.
