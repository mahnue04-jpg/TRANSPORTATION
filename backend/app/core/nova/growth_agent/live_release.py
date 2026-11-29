"""Owner-approval package for the Growth live subscription. Nothing is created."""

from __future__ import annotations

LIVE_PRODUCT_NAME = "AMICOR Nova Growth — Supervised Intake"
LIVE_LOOKUP_KEY = "nova_growth_supervised_intake_monthly_79_live"
LIVE_AMOUNT_CENTS = 7900
LIVE_WEBHOOK_PATH = "/api/nova/growth-agent/billing/webhook"
LIVE_WEBHOOK_EVENTS = (
    "checkout.session.completed",
    "invoice.payment_failed",
    "customer.subscription.deleted",
    "charge.refunded",
)

ACTIVATION_STEPS = (
    "Confirm Nova Operations service srv-dc0airgn74is73abtsbg, its database, and its Stripe credentials stay unchanged.",
    "Back up the production database. Do not drop, rename, or rewrite existing tables.",
    "Set NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED=true only for the approved production migration window.",
    "Run alembic upgrade 20261129_nova_ga_commercial against the production database. The revision only adds Growth subscription, payment-event, and website-inquiry tables and missing columns. Do not run upgrade head; the unapproved campaign-review draft stays a separate revision.",
    "Remove NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED after the revision is stamped. schema_ensure remains production-locked.",
    "Create the live Stripe product and monthly price only after a separate owner approval: 7900 USD cents, month interval, trial_days 0, lookup key nova_growth_supervised_intake_monthly_79_live.",
    "Store the live price id in NOVA_GROWTH_LIVE_PRICE_ID on the Growth service. Do not put it in Nova Operations.",
    "Create a Growth-only live webhook endpoint for /api/nova/growth-agent/billing/webhook with checkout.session.completed, invoice.payment_failed, customer.subscription.deleted, and charge.refunded.",
    "Store that endpoint secret in STRIPE_GROWTH_LIVE_WEBHOOK_SECRET on the Growth service. Keep the test webhook secret separate.",
    "Set NOVA_GROWTH_WEBSITE_INTAKE_TOKEN and NOVA_GA_WEBSITE_INTAKE_ORG_ID on Growth, then set the matching Cloudflare Pages secrets LEAD_WEBHOOK_URL and LEAD_WEBHOOK_TOKEN. The public form stays POST /api/leads.",
    "Publish website/growth-agent/index.html only as a closed commercial page. Its button requests a consultation and does not open checkout.",
    "Leave NOVA_GROWTH_CUSTOMER_SALES_ENABLED unset and do not point the public button at Stripe until a later owner sales approval.",
)


def live_price_creation_allowed() -> bool:
    """Live Growth prices are not created by this release."""
    return False


def live_stripe_proposal() -> dict:
    """Reviewed live configuration. Stripe is not called."""
    return {
        "approval_state": "pending_owner_approval",
        "created": False,
        "livemode_created": False,
        "public_sales": False,
        "charge": False,
        "create_live_price": live_price_creation_allowed(),
        "operations_isolated": True,
        "product_name": LIVE_PRODUCT_NAME,
        "lookup_key": LIVE_LOOKUP_KEY,
        "amount_cents": LIVE_AMOUNT_CENTS,
        "currency": "usd",
        "interval": "month",
        "trial_days": 0,
        "webhook_path": LIVE_WEBHOOK_PATH,
        "webhook_events": list(LIVE_WEBHOOK_EVENTS),
        "webhook_secret_env": "STRIPE_GROWTH_LIVE_WEBHOOK_SECRET",
        "price_id_env": "NOVA_GROWTH_LIVE_PRICE_ID",
        "schema_approval_env": "NOVA_GROWTH_PRODUCTION_SCHEMA_APPROVED",
        "migration": "20261129_nova_ga_commercial",
        "activation_steps": list(ACTIVATION_STEPS),
    }
