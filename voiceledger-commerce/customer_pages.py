"""Customer-facing pages for isolated VoiceLedger TEST commerce."""
from pathlib import Path
import secrets

from fastapi.responses import HTMLResponse


ASSETS = Path(__file__).with_name("customer_web")
TITLES = {
    "checkout": "Get VoiceLedger Pro",
    "complete": "Your VoiceLedger purchase",
    "recover": "Recover your purchase",
    "cancel": "Checkout cancelled",
}


def customer_page(view, *, checkout_enabled=False, production=False):
    nonce = secrets.token_urlsafe(24)
    template = (ASSETS / "layout.html").read_text(encoding="utf-8")
    content = (ASSETS / f"{view}.html").read_text(encoding="utf-8")
    if view == "checkout" and not checkout_enabled:
        prefix = "" if production else "TEST "
        content = content.split("<!-- checkout form -->")[0] + f'<p class="notice">{prefix}checkout is currently closed.</p>'
    if production and "<!-- staging access -->" in content:
        before, _, rest = content.partition("<!-- staging access -->")
        content = before + rest.partition("<!-- /staging access -->")[2]
    content = content.replace("{{mode_suffix}}", "" if production else " TEST")
    content = content.replace("{{email_label}}", "Purchase email" if production else "TEST email")
    html = (
        template.replace("{{title}}", TITLES[view])
        .replace("{{view}}", view)
        .replace("{{mode}}", "live" if production else "test")
        .replace("{{banner}}", "Minnesota purchases · Secure Stripe checkout" if production
                 else "Stripe test-mode · No real charges")
        .replace("{{content}}", content)
        .replace("{{style}}", (ASSETS / "style.css").read_text(encoding="utf-8"))
        .replace("{{script}}", (ASSETS / "customer.js").read_text(encoding="utf-8"))
        .replace("{{nonce}}", nonce)
    )
    return HTMLResponse(html, headers={
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": (
            f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
            "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
        ),
    })
