"""Generate the static AMICOR public website. Output is plain HTML."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from catalog import footer_links, status_table

ROOT = Path(__file__).resolve().parent
CASTING_PRODUCT = "Nova Casting & Auditions"
CASTING_EARLY_ACCESS = "/early-access/?product=" + quote(CASTING_PRODUCT)
# Official public origin. Cloudflare Pages host amicor-public.pages.dev remains the underlying project host only.
ORIGIN = "https://getamicor.com"

NAV = [
    ("/business-services/", "Services"),
    ("/products/", "Products"),
    ("/nova-growth/", "Growth"),
    ("/nova-snap/", "AMICOR Snap"),
    ("/solutions/", "Solutions"),
    ("/pricing/", "Pricing"),
    ("/resources/", "Resources"),
    ("/about/", "Company"),
    ("/contact/", "Contact"),
]


def asset_prefix(depth: int) -> str:
    return "../" * depth if depth else ""


def _svg(paths: str) -> str:
    return (
        '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f"{paths}</svg>"
    )


ICONS = {
    "observe": _svg(
        '<circle cx="12" cy="12" r="3"/><path d="M2.5 12C4.8 7.8 8.1 5.5 12 5.5S19.2 7.8 21.5 12C19.2 16.2 15.9 18.5 12 18.5S4.8 16.2 2.5 12Z"/>'
    ),
    "recommend": _svg(
        '<path d="M12 3v4"/><path d="M12 17v4"/><path d="M4.8 6.2 7.6 8.4"/><path d="M16.4 15.6 19.2 17.8"/>'
        '<path d="M3 12h4"/><path d="M17 12h4"/><circle cx="12" cy="12" r="3.2"/>'
    ),
    "approval": _svg(
        '<circle cx="12" cy="8" r="3"/><path d="M5.5 19c.8-3 3.3-4.8 6.5-4.8s5.7 1.8 6.5 4.8"/>'
        '<path d="m9.2 12.8 1.8 1.8 3.6-3.8"/>'
    ),
    "verify": _svg(
        '<path d="M20 7.2 10.4 17 4.8 11.3"/><path d="M20 12v7.2H4V4.8h10"/>'
    ),
    "audit": _svg(
        '<path d="M8 4.5h8.5A2.5 2.5 0 0 1 19 7v12.5H8A2.5 2.5 0 0 1 5.5 17V7A2.5 2.5 0 0 1 8 4.5Z"/>'
        '<path d="M8.8 9.5h6.5M8.8 13h6.5M8.8 16.5H13"/>'
    ),
    "live": _svg(
        '<path d="M3 12h3l2.2-5 3.6 10L14.8 9 17 12h4"/>'
    ),
    "intel": _svg(
        '<path d="M12 3.5 19 7.2v9.6L12 20.5 5 16.8V7.2L12 3.5Z"/><path d="M12 8.2v7.6M8.6 10.2 12 12l3.4-1.8"/>'
    ),
    "controls": _svg(
        '<path d="M12 3.5 19.5 7v5.2c0 4.2-3 7.2-7.5 8.3-4.5-1.1-7.5-4.1-7.5-8.3V7L12 3.5Z"/><path d="m8.8 12.2 2.2 2.2 4.4-4.5"/>'
    ),
    "exception": _svg(
        '<path d="M12 4.2 21 19.5H3L12 4.2Z"/><path d="M12 10v4.2"/><path d="M12 17.2h.01"/>'
    ),
    "compare": _svg(
        '<rect x="3.5" y="4.5" width="7.2" height="15" rx="1.4"/><rect x="13.3" y="4.5" width="7.2" height="15" rx="1.4"/>'
        '<path d="M8 9.2h0M8 12h0M8 14.8h0M17.2 9.2h0M17.2 12h0"/>'
    ),
    "trail": _svg(
        '<path d="M6 5.5v13"/><circle cx="6" cy="6.2" r="1.6"/><circle cx="6" cy="12" r="1.6"/><circle cx="6" cy="17.8" r="1.6"/>'
        '<path d="M9.2 6.2H19M9.2 12H16M9.2 17.8H18"/>'
    ),
    "transport": _svg(
        '<path d="M3.5 15.2h17V10l-3.2-4.4H3.5v9.6Z"/><path d="M13.8 5.6V10h6.7"/><circle cx="7.2" cy="17.4" r="1.6"/><circle cx="16.6" cy="17.4" r="1.6"/>'
    ),
    "nemt": _svg(
        '<path d="M3.8 15h16.4v-4.6L16.8 6H3.8V15Z"/><circle cx="7.4" cy="17.2" r="1.5"/><circle cx="16.4" cy="17.2" r="1.5"/>'
        '<path d="M11.2 7.4v4.4M9 9.6h4.4"/>'
    ),
    "courier": _svg(
        '<path d="M3.8 8.2 12 4.6l8.2 3.6v8.8L12 20.4 3.8 17V8.2Z"/><path d="M12 4.6v15.8M3.8 8.2 12 12l8.2-3.8"/>'
    ),
    "fleet": _svg(
        '<rect x="3.2" y="11.2" width="8.2" height="6.2" rx="1"/><rect x="12.6" y="6.6" width="8.2" height="6.2" rx="1"/>'
        '<circle cx="5.6" cy="18.4" r="1.1"/><circle cx="9.2" cy="18.4" r="1.1"/><circle cx="15" cy="13.8" r="1.1"/><circle cx="18.6" cy="13.8" r="1.1"/>'
    ),
    "field": _svg(
        '<path d="M14.8 4.8 9.4 14.2l2.3.6.6 2.3 5.4-9.4-2.9-2.9Z"/><path d="M5.2 19.2h6.4"/>'
    ),
}


def icon_mark(name: str) -> str:
    return f'<span class="icon-mark" aria-hidden="true">{ICONS[name]}</span>'


def icon_card(name: str, title: str, body: str) -> str:
    return f'<article class="card icon-card">{icon_mark(name)}<h3>{title}</h3><p>{body}</p></article>'


def card_visual(prefix: str, filename: str, alt: str) -> str:
    return (
        f'<div class="card-visual">'
        f'<img src="{prefix}assets/img/{filename}" alt="{alt}" width="640" height="280" loading="lazy" decoding="async">'
        f"</div>"
    )


def icon_step(number: str, name: str, title: str, body: str) -> str:
    return (
        f'<div class="step">{icon_mark(name)}<div><p class="step-index">{number}</p>'
        f"<h3>{title}</h3><p>{body}</p></div></div>"
    )


def nova_shell() -> str:
    return """
      <aside class="nova-shell" aria-label="Illustrative AMICOR interface">
        <div class="nova-shell-top">
          <div class="nova-dots" aria-hidden="true"><span></span><span></span><span></span></div>
          <strong>AMICOR</strong>
          <span class="chip chip-early">Sample workspace</span>
        </div>
        <div class="nova-shell-body">
          <nav class="nova-side" aria-label="Illustrative product navigation">
            <span class="is-active">Today</span>
            <span>Work &amp; Revenue</span>
            <span>Tasks</span>
            <span>Approvals</span>
            <span>Reports</span>
          </nav>
          <div class="nova-main">
            <div class="nova-metrics">
              <div class="nova-metric"><small>Opportunities</small><b>Queue</b></div>
              <div class="nova-metric"><small>Active work</small><b>In review</b></div>
              <div class="nova-metric"><small>Revenue</small><b>Owner-confirmed</b></div>
            </div>
            <div class="nova-list">
              <div><span>Work pipeline</span><span>Owner review</span></div>
              <div><span>Client billed</span><span>Context only</span></div>
              <div><span>AMICOR expected</span><span>Approved estimate</span></div>
              <div><span>AMICOR received</span><span>Owner-confirmed</span></div>
            </div>
            <div class="nova-assistant">Nova assistant: draft the next owner-review item. Nothing is sent or charged from this public page.</div>
          </div>
        </div>
      </aside>
      <p class="caption">Illustrative product interface. Not live customer, payment, or operational data.</p>
    """


def page(
    *,
    path: str,
    title: str,
    description: str,
    current: str,
    depth: int,
    body: str,
    theme: str = "corporate",
    robots: str = "index,follow",
    prefix: str | None = None,
) -> str:
    if prefix is None:
        prefix = asset_prefix(depth)
    nav = []
    for href, label in NAV:
        current_attr = ' aria-current="page"' if href == current else ""
        nav.append(f'<a href="{href}"{current_attr}>{label}</a>')
    nav_html = "\n          ".join(nav)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <!-- Google Tag Manager -->
  <script>(function(w,d,s,l,i){{w[l]=w[l]||[];w[l].push({{'gtm.start':
  new Date().getTime(),event:'gtm.js'}});var f=d.getElementsByTagName(s)[0],
  j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;j.src=
  'https://www.googletagmanager.com/gtm.js?id='+i+dl;f.parentNode.insertBefore(j,f);
  }})(window,document,'script','dataLayer','GTM-KTQ6Q68T');</script>
  <!-- End Google Tag Manager -->
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <meta name="description" content="{description}">
  <meta name="robots" content="{robots}">
  <link rel="canonical" href="{ORIGIN}{path}">
  <meta property="og:type" content="website">
  <meta property="og:site_name" content="AMICOR">
  <meta property="og:title" content="{title}">
  <meta property="og:description" content="{description}">
  <meta property="og:url" content="{ORIGIN}{path}">
  <meta property="og:image" content="{ORIGIN}/assets/logo.svg">
  <meta name="twitter:card" content="summary">
  <meta name="twitter:title" content="{title}">
  <meta name="twitter:description" content="{description}">
  <link rel="icon" href="{prefix}assets/logo.svg">
  <link rel="apple-touch-icon" href="{prefix}assets/logo.svg">
  <link rel="stylesheet" href="{prefix}assets/css/site.css">
  <link rel="stylesheet" href="{prefix}assets/css/product-visuals.css">
  <script type="application/ld+json">
  {{
    "@context": "https://schema.org",
    "@type": "Organization",
    "name": "AMICOR HEALTH ISF LLC",
    "alternateName": "AMICOR",
    "url": "{ORIGIN}/",
    "description": "AMICOR is a Minnesota-based technology company developing AI-assisted software and providing human-reviewed business support. Our solutions focus on financial recordkeeping, business growth, digital operations, opportunity research, and creative production. We help individuals and businesses simplify everyday tasks, improve productivity, and organize their operations through technology.",
    "logo": "https://getamicor.com/assets/logo.svg",
    "@id": "https://getamicor.com/#organization",
    "email": "info@getamicor.com",
    "address": {{
      "@type": "PostalAddress",
      "addressRegion": "MN",
      "addressCountry": "US"
    }}
  }}
  </script>
</head>
<body class="theme-{theme}">
  <!-- Google Tag Manager (noscript) -->
  <noscript><iframe src="https://www.googletagmanager.com/ns.html?id=GTM-KTQ6Q68T"
  height="0" width="0" style="display:none;visibility:hidden"></iframe></noscript>
  <!-- End Google Tag Manager (noscript) -->
  <a class="skip" href="#main">Skip to content</a>
  <header class="site-header">
    <div class="wrap header-row">
      <a class="brand" href="/">
        <img src="{prefix}assets/logo.svg" alt="AMICOR" width="36" height="36">
        <span class="brand-copy">AMICOR</span>
      </a>
      <button class="menu-btn" type="button" data-menu-button aria-expanded="false" aria-controls="site-nav">Menu</button>
      <nav id="site-nav" class="nav" data-nav>
          {nav_html}
          <a class="nav-signin" href="/signin/">Sign In</a>
          <a class="nav-cta" href="https://amicor-health-isf-py.onrender.com/nova/anonymous-agent">Explore AMICOR</a>
      </nav>
    </div>
  </header>
  <main id="main">
    {body}
  </main>
  <footer class="site-footer">
    <div class="wrap footer-grid">
      <div class="footer-col">
        <strong>AMICOR</strong>
        <p>AMICOR HEALTH ISF LLC is a Minnesota technology company. Product availability varies. Unlaunched offerings are labeled Coming Soon, In Development, or Early Access.</p>
        <p><a href="mailto:info@getamicor.com">info@getamicor.com</a></p>
        <p>&copy; <span data-year></span> AMICOR HEALTH ISF LLC</p>
      </div>
      <div class="footer-col">
        <strong>Services &amp; Products</strong>
        <nav class="footer-links" aria-label="Footer product links">
          {footer_links()}
        </nav>
      </div>
      <div class="footer-col">
        <strong>Company</strong>
        <nav class="footer-links" aria-label="Footer company links">
          <a href="/about/">About</a>
          <a href="/early-access/">Early Access</a>
          <a href="/contact/">Contact</a>
          <a href="/privacy/">Privacy Policy</a>
          <a href="/terms/">Terms of Service</a>
          <a href="/software-terms/">Software Terms</a>
          <a href="/accessibility/">Accessibility</a>
        </nav>
      </div>
    </div>
  </footer>
  <script src="{prefix}assets/js/site-config.js"></script>
  <script src="{prefix}assets/js/site.js"></script>
</body>
</html>
"""


PAGES: list[dict[str, object]] = []


def add(path: str, filename: str, title: str, description: str, current: str, depth: int, body: str, theme: str = "corporate") -> None:
    PAGES.append(
        {
            "filename": filename,
            "html": page(
                path=path,
                title=title,
                description=description,
                current=current,
                depth=depth,
                body=body,
                theme=theme,
            ),
        }
    )


PRODUCT_STATUS_TABLE = status_table()

add(
    "/",
    "index.html",
    "AMICOR Nova — AI for What’s Next",
    "AMICOR Nova is the intelligent software platform connecting the AMICOR ecosystem. Find work. Do work. Get paid. All in one intelligent platform.",
    "/",
    0,
    f"""
    <section class="hero" aria-label="AMICOR Nova">
      <div class="wrap hero-split">
        <div>
          <p class="kicker">AMICOR · AMICOR Nova</p>
          <h1>AMICOR Nova</h1>
          <p class="lede"><strong style="color:var(--text)">AI for What’s Next.</strong></p>
          <p class="lede">Find work. Do work. Get paid. All in one intelligent platform.</p>
          <p>AMICOR Nova is the software layer of the AMICOR parent company. It helps operators coordinate AI-assisted work, business operations, delivery of work, and owner-confirmed revenue tracking. Humans stay in control.</p>
          <div class="hero-actions">
            <a class="btn btn-primary" href="/early-access/">Get Started</a>
            <a class="btn btn-ghost" href="/early-access/?intent=demo&amp;product=AMICOR%20Nova%20Work%20%26%20Revenue">Watch Demo</a>
          </div>
        </div>
        {nova_shell()}
      </div>
    </section>
    <section class="section" id="products">
      <div class="wrap">
        <p class="kicker">AMICOR ecosystem</p>
        <h2>Powerful Products. A Smarter, More Connected World.</h2>
        <p class="lede">One parent brand. Distinct products. Status labels are the public source of truth.</p>
        <article class="panel featured featured-work" style="margin:28px 0 24px">
          <span class="chip chip-early">Early Access / In Development</span>
          <h3>Work &amp; Revenue</h3>
          <p>Find work. Manage work. Track opportunities. Track owner-confirmed revenue. Stay in control.</p>
          <div class="cta-row">
            <a class="btn btn-primary" href="/work-revenue/">View Work &amp; Revenue</a>
            <a class="btn btn-ghost" href="/early-access/?product=AMICOR%20Nova%20Work%20%26%20Revenue">Request Early Access</a>
          </div>
        </article>
        <div class="grid grid-3">
          <article class="card">{card_visual("", "card-nova-today.jpg", "Illustrative AMICOR Today command center. Sample workspace, not live operator data.")}<span class="chip chip-early">Early Access</span><h3>AMICOR Today</h3><p>Intelligent daily command center for signed-in operators.</p><a class="card-link" href="/nova-today/">Learn more</a></article>
          <article class="card">{card_visual("", "card-nova-create.jpg", "Conceptual illustration of an image and video editing studio with storyboard frames.")}<span class="chip chip-dev">Supervised release</span><h3>AMICOR Creative Studio</h3><p>Plan scripts, storyboards, captions, and branded assets. This is not a separate Nova Create product.</p><a class="card-link" href="/nova-create/">Learn more</a></article>
          <article class="card featured-work">{card_visual("", "card-work-revenue.jpg", "Illustrative Work and Revenue workspace showing a sample pipeline, work queue, and owner-confirmed revenue labels. Not live customer or payment data.")}<span class="chip chip-early">Early Access</span><h3>Work &amp; Revenue</h3><p>Find work. Manage work. Track owner-confirmed revenue.</p><a class="card-link" href="/work-revenue/">Learn more</a></article>
          <article class="card">{card_visual("", "card-delivery.jpg", "Illustrative AMICOR Delivery operations map. Coming soon. Not a live ordering service.")}<span class="chip chip-soon">Coming Soon</span><h3>AMICOR Delivery</h3><p>Delivery technology and operations. Not commercially available.</p><a class="card-link" href="/deliver/">Learn more</a></article>
          <article class="card">{card_visual("", "card-lifesaver.jpg", "Illustrative Lifesaver connected-care concept. In development. Not a medical device or emergency service.")}<span class="chip chip-dev">In Development</span><h3>Lifesaver AI Care Cloud</h3><p>Connected care and health-technology initiative. Not a medical device or emergency service.</p><a class="card-link" href="/lifesaver/">Learn more</a></article>
          <article class="card">{card_visual("", "card-home-hub.jpg", "AMICOR Home Hub rotating tabletop smart hub concept. Future hardware. Not for sale.")}<span class="chip chip-future">Future Hardware</span><h3>AMICOR Home Hub</h3><p>Rotating tabletop smart hub for a connected home. Not for sale.</p><a class="card-link" href="/home-hub/">Learn more</a></article>
          <article class="card">{card_visual("", "card-farm-app.svg", "AMICOR Farm App illustration of field records. Coming soon, not for sale.")}<span class="chip chip-soon">Coming Soon</span><h3>AMICOR Farm App</h3><p>Planned mobile farm records and harvest tracking. Coming soon.</p><a class="card-link" href="/farm-app/">Learn more</a></article>
        </div>
      </div>
    </section>
    <section class="section" id="hardware">
      <div class="wrap">
        <h2>AMICOR future concepts</h2>
        <div class="hardware-grid">
          <article class="panel hardware-card">
            <span class="chip chip-future">Future Hardware</span>
            <h3>AMICOR Home Hub</h3>
            <p class="lede">See More. Care More. Be There.</p>
            <img src="assets/img/card-home-hub.jpg" alt="AMICOR Home Hub rotating tabletop smart hub concept. Future hardware. Not for sale." width="640" height="520">
            <a class="card-link" href="/home-hub/">Home Hub details</a>
          </article>
          <article class="panel hardware-card">
            <span class="chip chip-future">Future Hardware</span>
            <h3>AMICOR Farm App</h3>
            <p class="lede">Plan. Grow. Record.</p>
            <img src="assets/img/card-farm-app.svg" alt="AMICOR Farm App illustration of field records. Coming soon, not for sale." width="640" height="520">
            <a class="card-link" href="/farm-app/">AMICOR Farm App details</a>
          </article>
        </div>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>Built for real businesses</h2>
        <div class="grid grid-3">
          <article class="card"><h3>Human oversight</h3><p>Recommendations and drafts wait for owner or operator review. Approval is not submission.</p></article>
          <article class="card"><h3>AI-assisted workflows</h3><p>Nova assists with work intake, drafts, and operational context. It does not claim unattended production autonomy.</p></article>
          <article class="card"><h3>Secure architecture goals</h3><p>Tenant isolation, owner confirmation, and audit-minded records are product-design goals. This page is not a certification.</p></article>
          <article class="card"><h3>Scalable platform</h3><p>AMICOR Nova is designed as one software platform across work, operations, and future hardware gateways.</p></article>
          <article class="card"><h3>Connected ecosystem</h3><p>Health, Delivery, Lifesaver, Home Hub, and AMICOR Farm App sit under the AMICOR parent brand on different timelines.</p></article>
          <article class="card"><h3>Truthful status</h3><p>LIVE, Early Access, In Development, Coming Soon, and Future Hardware labels limit what is available today.</p></article>
        </div>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>Product status</h2>
        <p>This matrix is the source of truth for public claims on this website.</p>
        {PRODUCT_STATUS_TABLE}
      </div>
    </section>
    """,
)

add(
    "/health/",
    "health/index.html",
    "AMICOR Health — Private-Pay Transportation Technology",
    "AMICOR Health is AI-enabled private-pay transportation technology covering rider experience, dispatch intelligence, driver operations, and operational safety. In development.",
    "/health/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">AMICOR Health</p>
        <h1>Transportation technology with operational intelligence.</h1>
        <p class="lede">AMICOR Health is the company's AI-enabled private-pay transportation technology and operations platform. It is designed around rider experience, dispatch intelligence, driver operations, and operational safety.</p>
        <p class="notice">Status: In Development. This page does not claim that AMICOR currently holds a local operating license, including in Minneapolis, or that rides are generally available to the public. Public commercial transportation launch is not implied.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>Who this page is for</h2>
        <p class="lede">AMICOR Health is an ecosystem product inside one company. Different readers need different facts. The status label above applies to all of them.</p>
        <div class="grid grid-2" style="margin-top:24px">
          <article class="card"><h3>Customers</h3><p>Private-pay trip technology is in development. This website is not a consumer booking app and does not sell ride accounts.</p></article>
          <article class="card"><h3>Partners</h3><p>AMICOR Health is the transportation software and operations layer of the AMICOR ecosystem. Partnership conversations start from Early Access, not from a live market claim.</p></article>
          <article class="card"><h3>Insurers</h3><p>Use this page for product-scope review only. No coverage, risk-transfer, or licensed-market statements are made here.</p></article>
          <article class="card"><h3>Advisors</h3><p>Health is in development. Treat Coming Soon / In Development labels as limits on what is commercially available today.</p></article>
          <article class="card"><h3>Future drivers</h3><p>Driver tools are part of the intended platform. This site is not an application portal and does not invite public driving work in a licensed market.</p></article>
        </div>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>What the platform is designed to cover</h2>
        <div class="grid grid-2">
        <article class="card"><h3>Rider experience</h3><p>Clear trip requests, status visibility, and a supervised handoff from request to completion.</p></article>
        <article class="card"><h3>Dispatch intelligence</h3><p>Recommendations and operational context for dispatchers. Human approval remains part of the intended operating model.</p></article>
        <article class="card"><h3>Driver operations</h3><p>Assignment, acceptance, and lifecycle tools intended to keep drivers and dispatchers working from the same source of truth.</p></article>
        <article class="card"><h3>Operational safety</h3><p>Status checks, exception visibility, and audit-minded records. These are product-design goals, not certified performance results.</p></article>
        </div>
      </div>
    </section>
    """,
    "health",
)

add(
    "/deliver/",
    "deliver/index.html",
    "AMICOR Deliver — Local Delivery Technology",
    "AMICOR Deliver is planned local delivery technology and operations. Coming soon and in development. Not commercially available.",
    "/deliver/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">AMICOR Deliver</p>
        <h1>Local delivery technology, when it is ready.</h1>
        <p class="lede">AMICOR Deliver is a planned product for local delivery technology and operations. It is part of the same AMICOR ecosystem, not a separate company or a live marketplace.</p>
        <p class="notice">Status: Coming Soon / In Development. AMICOR Deliver is not commercially launched and is not accepting public delivery orders.</p>
        <div class="hero-actions"><a class="btn btn-primary" href="/early-access/?product=AMICOR%20Deliver">Join the interest list</a></div>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>What is planned</h2>
        <p class="lede">The intended platform covers request intake, courier assignment, route status, and operational oversight. These are design goals for a future product, not available services.</p>
        <div class="grid grid-2" style="margin-top:24px">
          <article class="card"><h3>Local delivery operations</h3><p>Software for coordinating pickup, handoff, and completion when the product is ready.</p></article>
          <article class="card"><h3>Courier workflow</h3><p>Planned assignment and status tools for couriers working inside the AMICOR ecosystem.</p></article>
          <article class="card"><h3>Shared operations intelligence</h3><p>Deliver is designed to sit beside AMICOR Health and the Autonomous Operations Agent, not as an isolated brand.</p></article>
          <article class="card"><h3>Not available today</h3><p>No consumer ordering, no merchant onboarding, and no courier hiring are offered on this website.</p></article>
        </div>
      </div>
    </section>
    """,
    "deliver",
)

add(
    "/technologies/",
    "technologies/index.html",
    "AMICOR Technologies — Software Product Catalog",
    "AMICOR Technologies is the software catalog for AMICOR products, starting with the Autonomous Operations Agent.",
    "/technologies/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">AMICOR Technologies</p>
        <h1>Software for operators who keep humans in control.</h1>
        <p class="lede">AMICOR Technologies is the software catalog inside the AMICOR parent brand. The first featured product page is the Autonomous Operations Agent — one technology offering, not the company and not AMICOR Health or AMICOR Deliver.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <article class="panel featured-work" style="margin-bottom:18px">
          <span class="chip chip-early">Early Access / In Development</span>
          <h2>Work &amp; Revenue</h2>
          <p>Find work. Manage work. Track owner-confirmed revenue. Stay in control.</p>
          <a class="btn btn-primary" href="/work-revenue/">View product</a>
        </article>
        <article class="panel">
          <span class="chip chip-early">Early Access / In Development</span>
          <h2>AMICOR Autonomous Operations Agent</h2>
          <p>AI that reviews operational state, recommends the next action, keeps humans in control, verifies results, and maintains an audit trail.</p>
          <a class="btn btn-primary" href="/technologies/autonomous-operations-agent/">View product</a>
        </article>
      </div>
    </section>
    """,
    "tech",
)

AOA_BODY = f"""
    <section class="hero">
      <div class="wrap">
        <p class="kicker">AMICOR Technologies → Autonomous Operations Agent</p>
        <h1>Autonomous Operations Agent</h1>
        <p class="lede">A supervised operations-intelligence product from AMICOR Technologies. It is one software offering inside the AMICOR parent brand — not the company itself, and not AMICOR Health or AMICOR Deliver.</p>
        <p class="notice">Status: Early Access / In Development. The agent observes, recommends, waits for human approval, verifies, and audits. It is not offered as unattended production execution.</p>
        <div class="loop-visual" aria-hidden="true">
          <span>{icon_mark("observe")}<small>Observe</small></span>
          <span>{icon_mark("recommend")}<small>Recommend</small></span>
          <span>{icon_mark("approval")}<small>Approve</small></span>
          <span>{icon_mark("verify")}<small>Verify</small></span>
          <span>{icon_mark("audit")}<small>Audit</small></span>
        </div>
        <div class="hero-actions">
          <a class="btn btn-primary" href="/early-access/?product=Autonomous%20Operations%20Agent&amp;intent=demo">Request Demo</a>
          <a class="btn btn-ghost" href="/early-access/?product=Autonomous%20Operations%20Agent">Request Early Access</a>
        </div>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>What it does</h2>
        <p class="lede">The product loop is observe, recommend, human approval, verify, and audit. After a person approves, existing operational systems perform the action. The agent does not run unattended production execution.</p>
        <div class="steps">
          {icon_step("1", "observe", "Observe", "Review current operational state from the systems you already run.")}
          {icon_step("2", "recommend", "Recommend", "Propose the next action using operational intelligence. A recommendation is not execution.")}
          {icon_step("3", "approval", "Human Approval", "Stop for a human decision. Operators, dispatchers, or administrators stay in control. Approved work continues through your current systems.")}
          {icon_step("4", "verify", "Verify", "Compare expected and actual state. Inconsistencies are reported, not silently repaired.")}
          {icon_step("5", "audit", "Audit", "Keep a correlated trail of what was observed, recommended, approved, and verified.")}
        </div>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>Capabilities</h2>
        <div class="grid grid-3">
          {icon_card("live", "Operational state review", "Review current operational signals without replacing the source of truth.")}
          {icon_card("intel", "Intelligent recommendations", "Surface the next recommended action. Recommendation is not dispatch execution.")}
          {icon_card("controls", "Human approval controls", "The agent stops at approval. Unattended production execution is not enabled.")}
          {icon_card("exception", "Exception detection", "Surface stale work, conflicting state, and missing handoffs for human review.")}
          {icon_card("compare", "Post-action verification", "After your system acts, confirm whether the result matches the expected state.")}
          {icon_card("trail", "Operational audit trail", "Follow observation, recommendation, approval, verification, and exceptions in one record.")}
        </div>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>Who it is for</h2>
        <p class="lede">The Autonomous Operations Agent is for operators who want supervised intelligence on work they already run. It is not a booking marketplace and not a live delivery or licensed-ride service.</p>
        <div class="grid grid-2">
          {icon_card("transport", "Transportation", "Operators who need a supervised recommendation layer on current trip and assignment work.")}
          {icon_card("nemt", "NEMT", "Non-emergency medical transportation teams that keep humans in the approval path.")}
          {icon_card("courier", "Courier / Delivery", "Courier and local delivery operations that want observation and audit without unattended execution.")}
          {icon_card("fleet", "Fleet operations", "Fleet coordinators who need recommended next actions and a verifiable record.")}
          {icon_card("field", "Field-service operations", "Field teams that need the same observe-recommend-approve-verify loop across jobs and exceptions.")}
        </div>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>Preliminary pricing</h2>
        <p class="notice">Preliminary pricing / subject to change before commercial launch. These figures are planning prices, not an offer to sell. There is no payment checkout on this website.</p>
        <div class="price-grid" style="margin-top:20px">
          <article class="card price">
            <span class="chip chip-early">Early Access</span>
            <h3>Contact AMICOR</h3>
            <p>Supervised evaluation. Request Early Access or a demo.</p>
            <div class="cta-row">
              <a class="btn btn-primary" href="/early-access/?product=Autonomous%20Operations%20Agent&amp;intent=demo">Request Demo</a>
              <a class="btn btn-ghost" href="/early-access/?product=Autonomous%20Operations%20Agent">Request Early Access</a>
            </div>
          </article>
          <article class="card price">
            <span class="chip chip-dev">Planned</span>
            <h3>Starter</h3>
            <strong>planned $29/month</strong>
            <ul class="plan-features">
              <li>1 operations workspace</li>
              <li>Operational state review dashboard</li>
              <li>Intelligent recommendations</li>
              <li>Human approval workflow</li>
              <li>Basic verification status</li>
              <li>Basic audit trail</li>
              <li>Email support</li>
            </ul>
          </article>
          <article class="card price">
            <span class="chip chip-dev">Planned</span>
            <h3>Growth</h3>
            <strong>planned $99/month</strong>
            <ul class="plan-features">
              <li>Everything in Starter</li>
              <li>Up to 3 operations workspaces</li>
              <li>Advanced exception detection</li>
              <li>Enhanced verification reporting</li>
              <li>Deeper audit history</li>
              <li>Basic integration / webhook readiness</li>
              <li>Priority email support</li>
            </ul>
          </article>
          <article class="card price">
            <span class="chip chip-soon">Enterprise</span>
            <h3>Business / Enterprise</h3>
            <strong>Contact Sales</strong>
            <p>Scoped after a conversation. No checkout.</p>
            <ul class="plan-features">
              <li>Everything in Growth</li>
              <li>Multi-team / multi-operator support</li>
              <li>Custom workflows</li>
              <li>Integration support</li>
              <li>Admin / governance controls</li>
              <li>Custom onboarding</li>
              <li>Higher support level</li>
              <li>Commercial scoping after a conversation</li>
            </ul>
          </article>
        </div>
      </div>
    </section>
"""

add(
    "/technologies/autonomous-operations-agent/",
    "technologies/autonomous-operations-agent/index.html",
    "AMICOR Autonomous Operations Agent — Early Access Software",
    "The Autonomous Operations Agent is an AMICOR Technologies product: observe, recommend, human approval, verify, and audit. Early access. Preliminary pricing. Not the AMICOR company, Health, or Deliver.",
    "/technologies/",
    2,
    AOA_BODY,
    "tech",
)

add(
    "/lifesaver/",
    "lifesaver/index.html",
    "Lifesaver AI Care Cloud — AMICOR Health Technology Initiative",
    "Lifesaver AI Care Cloud is an AMICOR health-technology initiative for a connected, home-centered ecosystem. In development. Not a medical or emergency service.",
    "/lifesaver/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">AMICOR health technology</p>
        <h1>Lifesaver AI Care Cloud</h1>
        <p class="lede">Lifesaver is an AMICOR initiative for a connected health-technology ecosystem: future Home Hub integration, a connected-device framework, and home-centered software services.</p>
        <p class="notice">Status: In Development. This is not a diagnostic product, emergency-response service, or clinically validated medical device. No regulatory approval or clinical-performance claims are made here.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>A connected health-technology direction</h2>
        <p class="lede">Lifesaver is software and architecture work inside the AMICOR ecosystem. It is not a substitute for clinical care, 911, or licensed medical devices.</p>
        <div class="grid grid-2" style="margin-top:24px">
          <article class="card"><h3>Connected health ecosystem</h3><p>A planned software environment that coordinates home, account, and operations services under the AMICOR brand.</p></article>
          <article class="card"><h3>Future Home Hub</h3><p>Designed to work with the planned AMICOR Home Hub as a local physical gateway, when that hardware exists.</p></article>
          <article class="card"><h3>Connected-device framework</h3><p>A future framework for linking compatible devices through privacy-minded account services. No device catalog is offered for sale here.</p></article>
          <article class="card"><h3>Privacy-centered architecture</h3><p>The intended design keeps household controls at the edge where possible and treats cloud services as complementary, not as a claim of certified privacy compliance.</p></article>
        </div>
      </div>
    </section>
    """,
    "lifesaver",
)

add(
    "/home-hub/",
    "home-hub/index.html",
    "AMICOR Home Hub — Planned Physical Gateway",
    "The AMICOR Home Hub is a planned physical gateway for local edge intelligence, device connectivity, and privacy controls. Future hardware. In development.",
    "/home-hub/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Future hardware</p>
        <h1>AMICOR Home Hub</h1>
        <p class="lede">See More. Care More. Be There.</p>
        <p>The Home Hub is the planned rotating tabletop smart hub and local edge gateway into the AMICOR ecosystem. It is intended to keep more device control at the edge of the home. It does not contain every AMICOR backend system locally.</p>
        <p class="notice">Status: Future Hardware / In Development. The Home Hub is not available for purchase and is not a certified medical or emergency device.</p>
        <img src="../assets/img/card-home-hub.jpg" alt="Conceptual illustration of a rotating tabletop smart display. Future hardware, not for sale." width="1280" height="720" style="margin-top:24px;max-width:640px;border-radius:20px">
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>Two layers, one ecosystem</h2>
        <div class="grid grid-2">
          <article class="panel">
            <h3>HOME HUB</h3>
            <p>Physical / edge gateway. Local device connectivity, household privacy controls, and edge intelligence that stay with the home.</p>
          </article>
          <article class="panel">
            <h3>AMICOR CLOUD</h3>
            <p>The main intelligence and business platform: AI, operations, coordination, account services, and company systems that complement the hub.</p>
          </article>
        </div>
        <p class="lede" style="margin-top:24px">The Home Hub connects into the broader AMICOR ecosystem. Transportation, delivery, operations software, and account services remain cloud-side or operations-side systems. The hub is a gateway, not a complete AMICOR data center in the home.</p>
      </div>
    </section>
    """,
    "hub",
)

add(
    "/about/",
    "about/index.html",
    "About AMICOR — Minnesota Technology Company",
    "AMICOR HEALTH ISF LLC is a Minnesota technology company building an integrated ecosystem across health, transportation, delivery, AI operations, and future intelligent hardware.",
    "/about/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">About</p>
        <h1>A Minnesota technology company.</h1>
        <p class="lede">AMICOR HEALTH ISF LLC is a Minnesota-based company. The public brand is AMICOR. We build an integrated technology ecosystem across software, operations, and future hardware.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>Company facts we can state</h2>
        <div class="grid grid-2">
        <article class="card"><h3>Legal name</h3><p>AMICOR HEALTH ISF LLC. Public communications use AMICOR as the parent identity.</p></article>
        <article class="card"><h3>Location</h3><p>Minnesota, United States. This site does not publish a street address or invent office locations.</p></article>
        <article class="card"><h3>Integrated ecosystem</h3><p>Health, Deliver, Technologies, Lifesaver, and Home Hub are products and initiatives of one company, not separate public brands.</p></article>
        <article class="card"><h3>Software + operations + future hardware</h3><p>AMICOR combines operations software, future operating products, and planned physical gateways. Team size, customers, revenue, partnerships, certifications, and funding are not claimed here.</p></article>
        </div>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <p>We publish product status in plain language. Partners, insurers, grant reviewers, and advisors should treat Coming Soon, In Development, and Early Access labels as limits on what is commercially available today.</p>
      </div>
    </section>
    """,
)

add(
    "/early-access/",
    "early-access/index.html",
    "AMICOR Early Access and Partners",
    "Request AMICOR early access or partnership conversations. Validated form. Successful submit means AMICOR received the business inquiry.",
    "/early-access/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Partners / Early Access</p>
        <h1>Tell us what you want to explore.</h1>
        <p class="lede">Individuals and businesses can request access or feedback. Name, email, product and message are required; company, industry, company size and phone are optional. Only a confirmed lead-store submission counts as delivered. Do not send FMS statements, medical records, banking details or passwords.</p>
        <p class="form-error" data-form-error role="alert"></p>
        <p class="form-success" data-form-success tabindex="-1" aria-live="polite">Thank you. Your request was sent to AMICOR.</p>
        <form class="panel" data-early-access-form novalidate>
          <div class="hp" aria-hidden="true">
            <input name="middle_name_confirm" tabindex="-1" autocomplete="off" aria-hidden="true">
          </div>
          <label>Name <input name="name" autocomplete="name" required></label>
          <label>Company <span class="optional">(optional; leave blank if you are an individual)</span> <input name="company" autocomplete="organization"></label>
          <label>Email <input name="email" type="email" autocomplete="email" required></label>
          <label>Phone <span class="optional">(optional)</span> <input name="phone" type="tel" autocomplete="tel"></label>
          <label>Industry <span class="optional">(optional)</span> <input name="industry"></label>
          <label>Company size <span class="optional">(optional)</span>
            <select name="companySize">
              <option value="">Select</option>
              <option>1-10</option>
              <option>11-50</option>
              <option>51-200</option>
              <option>201-1000</option>
              <option>1000+</option>
            </select>
          </label>
          <label>Interested product
            <select name="product" id="product" required>
              <option value="">Select</option>
              <option>Autonomous Operations Agent</option>
              <option>AMICOR Nova Work &amp; Revenue</option>
              <option>AMICOR Nova Today</option>
              <option>AMICOR Nova Create</option>
              <option>AMICOR Health</option>
              <option>AMICOR Deliver</option>
              <option>Lifesaver AI Care Cloud</option>
              <option>Home Hub</option>
              <option>AMICOR Farm App</option>
              <option>Partnership</option>
              <option>Other</option>
            </select>
          </label>
          <label>Message <textarea name="message" rows="5" required></textarea></label>
          <label class="consent">
            <input name="consent" type="checkbox" value="yes" required>
            <span>I understand this is not a purchase, I have read the <a href="/privacy/">Privacy Policy</a> draft, I will not submit medical records or other sensitive health information, and I consent to AMICOR storing this business inquiry.</span>
          </label>
          <button class="btn btn-primary" type="submit">Submit request</button>
        </form>
      </div>
    </section>
    """,
)

add(
    "/contact/",
    "contact/index.html",
    "Contact AMICOR",
    "Contact AMICOR HEALTH ISF LLC through the public website. Minnesota technology company. Use the early-access form for product and partnership inquiries.",
    "/contact/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Contact</p>
        <h1>Start with the public channel.</h1>
        <p class="lede">AMICOR HEALTH ISF LLC is a Minnesota company. For product, partnership, and review inquiries, use the Early Access form first. You can also write to <a href="mailto:info@getamicor.com">info@getamicor.com</a>. This page does not publish a street address or a personal inbox.</p>
        <p class="notice">A success message on the Early Access form means AMICOR stored the inquiry. Mail to info@getamicor.com is a separate channel and is not required for that storage.</p>
        <p class="contact-channels">General contact: <a href="mailto:info@getamicor.com">info@getamicor.com</a></p>
        <div class="hero-actions">
          <a class="btn btn-primary" href="/early-access/">Open Early Access form</a>
          <a class="btn btn-ghost" href="/about/">About AMICOR</a>
        </div>
      </div>
    </section>
    """,
)


add(
    "/privacy/",
    "privacy/index.html",
    "Privacy Policy — AMICOR",
    "Business-draft privacy notice for the AMICOR public website. Not attorney-approved. AMICOR HEALTH ISF LLC, Minnesota.",
    "/privacy/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Business draft</p>
        <h1>Privacy Policy</h1>
        <p class="lede">This is a business draft for AMICOR HEALTH ISF LLC, a Minnesota company. It is not attorney-approved and is not a complete privacy program, HIPAA statement, or certification.</p>
        <p class="notice">Legal review is still required before this page is treated as governing terms. Do not submit medical records, diagnoses, insurance identifiers, or other sensitive health information through this website.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap grid grid-2">
        <article class="card"><h2>Who we are</h2><p>The public brand is AMICOR. The legal operator of this site is AMICOR HEALTH ISF LLC, Minnesota, United States. This page does not publish a street address.</p></article>
        <article class="card"><h2>What this site collects</h2><p>The Early Access form collects name, email, product interest, message, consent flag and timestamp; company, phone, industry and company size are optional. That is business-contact information, not clinical data.</p></article>
        <article class="card"><h2>How it is stored today</h2><p>When the Early Access form succeeds, the inquiry is stored in an AMICOR-owned Cloudflare lead store. An optional inbox webhook may be added later and must not replace that store. Browser storage is used only if live delivery fails.</p></article>
        <article class="card"><h2>What we do not claim</h2><p>This draft does not claim HIPAA compliance, medical-device compliance, sale of personal information, or that a live customer database already exists.</p></article>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>Cookies and analytics</h2>
        <p>This static site does not add a third-party analytics or advertising pixel. The browser may store a menu state or form fallback locally.</p>
        <h2>Questions</h2>
        <p>Use the <a href="/early-access/">Early Access form</a>, the <a href="/contact/">Contact</a> page, or <a href="mailto:info@getamicor.com">info@getamicor.com</a>. A form success message means AMICOR stored the business inquiry.</p>
      </div>
    </section>
    """,
)

add(
    "/terms/",
    "terms/index.html",
    "Terms of Service — AMICOR",
    "Business-draft website terms for AMICOR HEALTH ISF LLC. Not attorney-approved. No SLA, refund, or launch warranty.",
    "/terms/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Business draft</p>
        <h1>Terms of Service</h1>
        <p class="lede">These draft website terms describe use of the public AMICOR site operated by AMICOR HEALTH ISF LLC, Minnesota. They are not attorney-approved and are not a customer contract for transportation, delivery, software, or hardware.</p>
        <p class="notice">Legal review is still required. This page does not create warranties, refund rights, uptime promises, SLAs, insurance coverage, or licensed-market rights.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap grid grid-2">
        <article class="card"><h2>Informational site</h2><p>This website describes products and initiatives at different stages. Status labels — Early Access, In Development, Coming Soon, and Future Hardware — limit what is available today.</p></article>
        <article class="card"><h2>No commercial launch claim</h2><p>Using this site is not a booking, a delivery order, a software purchase, or a hardware sale. Preliminary prices are planning figures, not an offer to sell.</p></article>
        <article class="card"><h2>Acceptable use</h2><p>Do not misuse the form, attempt to inject content, or submit sensitive health information. We may ignore or discard abusive submissions.</p></article>
        <article class="card"><h2>As-is information</h2><p>Site content is provided as-is for public information. AMICOR does not warrant completeness, uninterrupted access, or fitness for a particular purpose on this page.</p></article>
      </div>
    </section>
    """,
)

add(
    "/software-terms/",
    "software-terms/index.html",
    "Software Terms — AMICOR",
    "Business-draft software terms for AMICOR Technologies early access. Not attorney-approved. Human approval required. No autonomous production execution.",
    "/software-terms/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Business draft</p>
        <h1>Software Terms</h1>
        <p class="lede">This draft applies to public discussion of AMICOR Technologies software, including the Autonomous Operations Agent. It is not attorney-approved and is not an executed license.</p>
        <p class="notice">Legal review is still required. There is no payment checkout on this website, no refund promise, no uptime SLA, and no grant of production execution rights.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap grid grid-2">
        <article class="card"><h2>Early Access / In Development</h2><p>The Autonomous Operations Agent is offered for supervised evaluation conversations only. It is not sold as unattended production execution.</p></article>
        <article class="card"><h2>Human approval</h2><p>The intended loop is observe, recommend, human approval, verify, and audit. After a person approves, existing operational systems perform the action.</p></article>
        <article class="card"><h2>Preliminary pricing</h2><p>Listed prices are preliminary and subject to change before commercial launch. Contact AMICOR is not an invoice.</p></article>
        <article class="card"><h2>Not a medical device</h2><p>AMICOR software described here is not a diagnostic product, emergency service, or certified medical device. No regulatory-approval claim is made.</p></article>
      </div>
    </section>
    """,
)

add(
    "/accessibility/",
    "accessibility/index.html",
    "Accessibility — AMICOR",
    "AMICOR accessibility goals for the public website. Business draft, not a WCAG certification.",
    "/accessibility/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Business draft</p>
        <h1>Accessibility</h1>
        <p class="lede">AMICOR HEALTH ISF LLC aims to keep this public website usable with keyboard, screen readers, and common phone sizes. This page is a business draft, not a WCAG certification or legal accessibility audit.</p>
        <p class="notice">Legal and accessibility review is still required. We do not claim certified conformance.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap grid grid-2">
        <article class="card"><h2>Current goals</h2><p>Skip link, labeled form fields, visible focus, heading order, 44-pixel tap targets, and text alternatives for the logo.</p></article>
        <article class="card"><h2>Known limits</h2><p>Legal pages remain drafts. The status table may scroll horizontally on small screens.</p></article>
        <article class="card"><h2>Reporting a barrier</h2><p>Describe the page and the barrier through the <a href="/early-access/">Early Access form</a> or <a href="mailto:info@getamicor.com">info@getamicor.com</a>.</p></article>
        <article class="card"><h2>What this is not</h2><p>This statement is not a guarantee, not an ADA legal opinion, and not a claim that every AMICOR product interface is covered.</p></article>
      </div>
    </section>
    """,
)


add(
    "/products/",
    "products/index.html",
    "AMICOR Products — Nova, Delivery, Lifesaver, Hardware",
    "AMICOR products include AMICOR Today, Nova Create, Work & Revenue, Delivery, Lifesaver, Home Hub, and AMICOR Farm App. Status labels limit what is available today.",
    "/products/",
    1,
    f"""
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Products</p>
        <h1>One ecosystem. Clear product lines.</h1>
        <p class="lede">AMICOR Nova is the intelligent software platform. Delivery, Lifesaver, and hardware remain separate products under the AMICOR parent brand.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap grid grid-2">
        <article class="card featured-work">{card_visual("../", "card-work-revenue.jpg", "Illustrative Work and Revenue workspace showing a sample pipeline, work queue, and owner-confirmed revenue labels. Not live customer or payment data.")}<span class="chip chip-early">Early Access</span><h3>Work &amp; Revenue</h3><p>Find work. Manage work. Track owner-confirmed revenue.</p><a class="card-link" href="/work-revenue/">Open product page</a></article>
        <article class="card">{card_visual("../", "card-casting.jpg", "Illustrative AMICOR Casting and Auditions candidate review. Sandbox preview only; no public applications.")}<span class="chip chip-early">Sandbox Preview</span><h3>AMICOR Casting &amp; Auditions</h3><p>Explore consent-aware audition and casting workflows with human review. Public submissions are not enabled.</p><a class="card-link" href="{CASTING_EARLY_ACCESS}">Request preview</a></article>
        <article class="card">{card_visual("../", "card-nova-today.jpg", "Illustrative AMICOR Today command center. Sample workspace, not live operator data.")}<span class="chip chip-early">Early Access</span><h3>AMICOR Today</h3><p>Intelligent daily command center.</p><a class="card-link" href="/nova-today/">Open product page</a></article>
        <article class="card">{card_visual("../", "card-nova-create.jpg", "Conceptual illustration of an image and video editing studio with storyboard frames.")}<span class="chip chip-dev">Supervised release</span><h3>AMICOR Creative Studio</h3><p>Plan scripts, storyboards, captions, and branded assets.</p><a class="card-link" href="/nova-create/">Open product page</a></article>
        <article class="card">{card_visual("../", "card-delivery.jpg", "Illustrative AMICOR Delivery operations map. Coming soon. Not a live ordering service.")}<span class="chip chip-soon">Coming Soon</span><h3>AMICOR Delivery</h3><p>Delivery technology and operations.</p><a class="card-link" href="/deliver/">Open product page</a></article>
        <article class="card">{card_visual("../", "card-lifesaver.jpg", "Illustrative Lifesaver connected-care concept. In development. Not a medical device or emergency service.")}<span class="chip chip-dev">In Development</span><h3>Lifesaver AI Care Cloud</h3><p>Connected care initiative. Not a medical device.</p><a class="card-link" href="/lifesaver/">Open product page</a></article>
        <article class="card">{card_visual("../", "card-home-hub.jpg", "AMICOR Home Hub rotating tabletop smart hub concept. Future hardware. Not for sale.")}<span class="chip chip-future">Future Hardware</span><h3>Home Hub</h3><p>See More. Care More. Be There.</p><a class="card-link" href="/home-hub/">Open product page</a></article>
        <article class="card">{card_visual("../", "card-farm-app.svg", "AMICOR Farm App illustration of field records. Coming soon, not for sale.")}<span class="chip chip-soon">Coming Soon</span><h3>AMICOR Farm App</h3><p>Plan. Grow. Record.</p><a class="card-link" href="/farm-app/">Open product page</a></article>
        <article class="card">{card_visual("../", "card-operations.jpg", "Illustrative AMICOR Operations Agent digital workflows; human-supervised.")}<span class="chip chip-early">Early Access</span><h3>Operations Agent</h3><p>Supervised observe-recommend-approve software.</p><a class="card-link" href="/technologies/autonomous-operations-agent/">Open product page</a></article>
      </div>
    </section>
    <section class="section"><div class="wrap"><h2>Product status</h2>{PRODUCT_STATUS_TABLE}</div></section>
    """,
)

add(
    "/solutions/",
    "solutions/index.html",
    "AMICOR Solutions — Work, Operations, and Connected Platforms",
    "AMICOR solutions cover finding work, managing work, tracking owner-confirmed revenue, operations software, delivery technology, and future connected hardware.",
    "/solutions/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Solutions</p>
        <h1>Work, operations, and connected platforms.</h1>
        <p class="lede">AMICOR Nova helps operators find work, do work, and track owner-confirmed revenue. Other AMICOR products cover transportation technology, planned delivery, and future hardware.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap grid grid-2">
        <article class="card"><h3>Find and manage work</h3><p>Opportunity intake, work queues, and owner-review gates. <a href="/business-services/">Business Services</a>
          <a href="/ask-nova/">Ask Nova</a>
          <a href="/nova-operations/">Operations Agent</a>
          <a href="/work-revenue/">Work &amp; Revenue</a></p></article>
        <article class="card"><h3>Track revenue honestly</h3><p>Expected, billed, and received stay separate. Received means owner-confirmed. <a href="/work-revenue/">Revenue tracking</a></p></article>
        <article class="card"><h3>Daily command</h3><p>A signed-in Today view for operator attention. <a href="/nova-today/">AMICOR Today</a></p></article>
        <article class="card"><h3>Supervised operations AI</h3><p>Observe, recommend, approve, verify, audit. <a href="/nova-operations/">AMICOR Operations Agent</a></p></article>
        <article class="card"><h3>Communications</h3><p>Signed-in messages and drafts. Live calling is not available, and this is not Synapse Meeting. <a href="/nova-snap/">AMICOR Snap</a></p></article>
        <article class="card"><h3>Delivery technology</h3><p>Planned local delivery operations. Not commercially available. <a href="/deliver/">AMICOR Delivery</a></p></article>
        <article class="card"><h3>Connected home and farm</h3><p>Future Home Hub and planned Farm App concepts. <a href="/home-hub/">Home Hub</a> · <a href="/farm-app/">AMICOR Farm App</a></p></article>
      </div>
    </section>
    """,
)

add(
    "/pricing/",
    "pricing/index.html",
    "AMICOR Pricing — Preliminary Planning Figures",
    "AMICOR publishes preliminary planning prices for the Autonomous Operations Agent. There is no checkout. Work & Revenue pricing is available through Early Access conversation only.",
    "/pricing/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Pricing</p>
        <h1>Talk first. No checkout here.</h1>
        <p class="lede">This website does not sell software, rides, delivery, or hardware. Preliminary Operations Agent prices live on the product page and are subject to change.</p>
        <p class="notice">Work &amp; Revenue, AMICOR Today, and Nova Create do not have public list prices on this site. Use Early Access to start a conversation.</p>
        <div class="hero-actions">
          <a class="btn btn-primary" href="/early-access/">Request Early Access</a>
          <a class="btn btn-ghost" href="/technologies/autonomous-operations-agent/">Operations Agent prices</a>
        </div>
      </div>
    </section>
    """,
)

add(
    "/resources/",
    "resources/index.html",
    "AMICOR Resources",
    "Public AMICOR resources: product pages, technologies, legal drafts, and accessibility goals.",
    "/resources/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Resources</p>
        <h1>Public information only.</h1>
        <p class="lede">These links stay on the AMICOR public website. They are not internal admin tools.</p>
      </div>
    </section>
    <section class="section">
      <div class="wrap grid grid-2">
        <article class="card"><h3>Technologies</h3><p>Software catalog and Operations Agent.</p><a class="card-link" href="/technologies/">Open</a></article>
        <article class="card"><h3>Product catalog</h3><p>One card per product, with status labels. <a class="card-link" href="/products/">Open the catalog</a></p></article>
        <article class="card"><h3>Software Terms</h3><p>Business-draft software terms. Not attorney-approved.</p><a class="card-link" href="/software-terms/">Open</a></article>
        <article class="card"><h3>Accessibility</h3><p>Website accessibility goals. Not a WCAG certification.</p><a class="card-link" href="/accessibility/">Open</a></article>
        <article class="card"><h3>Privacy</h3><p>Business-draft privacy notice.</p><a class="card-link" href="/privacy/">Open</a></article>
        <article class="card"><h3>Contact</h3><p>Early Access form and info@getamicor.com.</p><a class="card-link" href="/contact/">Open</a></article>
      </div>
    </section>
    """,
)

add(
    "/signin/",
    "signin/index.html",
    "AMICOR Sign In — Early Access Only",
    "AMICOR Nova sign-in is provided to approved early-access operators. This public website does not host a customer login.",
    "/signin/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Sign In</p>
        <h1>Operator access is not on this public site.</h1>
        <p class="lede">AMICOR Nova workspaces are provided to approved early-access operators. This website does not host a public customer login and does not open Health, Delivery, or Lifesaver backends.</p>
        <p class="notice">There is no password form here. Request Early Access if you want to be considered.</p>
        <div class="hero-actions">
          <a class="btn btn-primary" href="/early-access/">Request Early Access</a>
          <a class="btn btn-ghost" href="/contact/">Contact AMICOR</a>
        </div>
      </div>
    </section>
    """,
)

add(
    "/work-revenue/",
    "work-revenue/index.html",
    "Work & Revenue — Find Work. Manage Work. Track Revenue.",
    "Work & Revenue helps operators find work, manage work, and track owner-confirmed revenue. Early access. No live external submission or payment collection from this public site.",
    "/work-revenue/",
    1,
    f"""
    <section class="hero">
      <div class="wrap hero-split">
        <div>
          <p class="kicker">AMICOR software</p>
          <h1>Work &amp; Revenue</h1>
          <p class="lede">Find work. Manage work. Track revenue. Stay in control.</p>
          <p class="notice">Status: Early Access / In Development. This public page does not enable live external submissions, client contact, or financial execution.</p><p class="notice">Owner-reviewed opportunity intake and saved task/CSV processing are in staged development. This public site cannot autonomously submit job applications or confirm earned revenue. <a href="/launch-status/">See the current status of all Nova agents</a>.</p>
          <div class="hero-actions">
            <a class="btn btn-primary" href="/early-access/?product=AMICOR%20Nova%20Work%20%26%20Revenue">Request Early Access</a>
            <a class="btn btn-ghost" href="/early-access/?intent=demo&amp;product=AMICOR%20Nova%20Work%20%26%20Revenue">Watch Demo</a>
          </div>
        </div>
        {nova_shell()}
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>What operators can review</h2>
        <div class="grid grid-3">
          <article class="card"><h3>Opportunity pipeline</h3><p>Intake and qualification context. An opportunity is not received cash.</p></article>
          <article class="card"><h3>Work queue</h3><p>Active work, owner-action items, and archived history kept distinguishable.</p></article>
          <article class="card"><h3>Owner facts</h3><p>Verified and owner-provided facts. Secrets are not displayed on this public site.</p></article>
          <article class="card"><h3>Approvals</h3><p>Owner review is required. Approved is not submitted.</p></article>
          <article class="card"><h3>Reconciliation</h3><p>Expected, billed context, and owner-confirmed received stay separate.</p></article>
          <article class="card"><h3>Partial payment status</h3><p>If an owner confirms 40 on an expected 100, the product must not report 100 received.</p></article>
        </div>
      </div>
    </section>
    <section class="section">
      <div class="wrap">
        <h2>Illustrative revenue labels</h2>
        <p class="lede">This sample explains product language. It is not AMICOR financial performance.</p>
        <div class="grid grid-3">
          <article class="card"><small>Client billed</small><h3>Context</h3><p>Opportunity, quote, or invoice-support draft. Not AMICOR cash.</p></article>
          <article class="card"><small>AMICOR expected</small><h3>Approved estimate</h3><p>Owner-approved expected revenue only.</p></article>
          <article class="card"><small>AMICOR received</small><h3>Owner-confirmed</h3><p>Ledger entries the owner confirmed. Never inferred from work completed.</p></article>
        </div>
        <p class="caption">Sample: expected 100, owner confirms 40, remaining 60 stays visible. Not a live ledger.</p>
      </div>
    </section>
    """,
    "work",
)

add(
    "/nova-today/",
    "nova-today/index.html",
    "AMICOR Today — Intelligent Command Center",
    "AMICOR Today is an intelligent daily command center for signed-in operators. Early access / in development.",
    "/nova-today/",
    1,
    f"""
    <section class="hero">
      <div class="wrap">
        <p class="kicker">AMICOR software</p>
        <h1>AMICOR Today</h1>
        <p class="lede">Intelligent daily command center. Today surfaces work, approvals, and owner-confirmed revenue summaries for signed-in operators.</p>
        <p class="notice">Status: Early Access / In Development. This public website does not open a live operator workspace.</p>
        <div class="hero-actions"><a class="btn btn-primary" href="/early-access/?product=AMICOR%20Nova%20Today">Request Early Access</a></div>
      </div>
    </section>
    <section class="section"><div class="wrap">{nova_shell()}</div></section>
    """,
    "tech",
)

add(
    "/nova-create/",
    "nova-create/index.html",
    "AMICOR Creative Studio — Planned $49 Commercial",
    "Explore the planned $49 AMICOR-branded 30-second Creative Studio commercial. Scripts, storyboards, and staged media tools stay in the signed-in Studio.",
    "/nova-create/",
    1,
    """
    <section class="hero"><div class="wrap"><p class="kicker">AMICOR software · Commercial offer</p><h1>AMICOR Creative Studio</h1><p class="lede">Explore the planned $49 AMICOR-branded 30-second walking commercial, or use the Studio to plan scripts, captions, storyboards, and staged assets. Nova Create is not a separate product.</p><div class="hero-actions"><a class="btn btn-primary" href="https://amicor-health-isf-py.onrender.com/nova/creative">Explore Creative Studio</a><a class="btn btn-ghost" href="/early-access/?product=Nova%20Creative%20Studio&amp;intent=demo">Request a Demo</a></div></div></section>
    <section class="section"><div class="wrap">
      <div class="notice" role="note"><strong>Availability:</strong> The planned 30-second commercial is <strong>$49 one-time</strong> with paid checkout pending owner approval. LIVE Stripe billing stays owner-gated on the production host until explicitly enabled. Paid Genova / FAL / Kling / D-ID generation and public ad publish remain <strong>off</strong>. Starting checkout does not purchase provider credits.</div>
      <h2>Commercial offer</h2>
      <div class="grid grid-3">
        <article class="card" id="studio-commercial-49">
          <h3>30-second commercial</h3>
          <p><strong>$49 one-time</strong></p>
          <p>AMICOR-branded walking commercial with narration, captions, and receipt after paid checkout reconciles in Studio.</p>
          <p><a class="btn btn-primary" href="https://amicor-health-isf-py.onrender.com/nova/creative">View Studio availability</a></p>
        </article>
        <article class="card"><h3>What you get</h3><p>Up to 30 seconds H.264/AAC MP4 on the local walking-commercial path, job status, and a Studio receipt. Internal render-cost ceiling remains tracked separately from the customer price.</p></article>
        <article class="card"><h3>What stays off</h3><p>Automatic billing, third-party vendor checkout, unrestricted paid video generation, and changes to the approved 60-second demo commercial.</p></article>
      </div>
      <h2>Plan, create, review</h2>
      <div class="grid grid-3"><article class="card"><h3>Content planning</h3><p>Build a brief, script, caption, and storyboard around your audience and goal.</p></article><article class="card"><h3>Media generation</h3><p>Image, video, and voice tools depend on configured providers, account permissions, and credits.</p></article><article class="card"><h3>Review &amp; export</h3><p>Review available outputs before publishing. Generation and exports may fail when providers or budgets are unavailable.</p></article></div>
      <p>Purchases are subject to AMICOR <a href="/software-terms/">software terms</a> and <a href="/privacy/">privacy</a> practices.</p>
    </div></section>
    """,
    "corporate",
)

add(
    "/farm-app/",
    "farm-app/index.html",
    "AMICOR Farm App — Farm Records Coming Soon",
    "AMICOR Farm App is a planned phone-friendly tool for field tasks, planting records, harvest logs and basic farm recordkeeping. Coming Soon.",
    "/farm-app/",
    1,
    """
    <section class="hero">
      <div class="wrap">
        <p class="kicker">Coming Soon · Farm software concept</p>
        <h1>AMICOR Farm App</h1>
        <p class="lede">Plan. Grow. Record.</p>
        <p>AMICOR Farm App is an early concept for small growers to record fields, planting, harvests, tasks, supplies and basic farm expenses on their phones. The features are not built yet.</p>
        <p class="notice">Status: Coming Soon / Concept. AMICOR Farm App is not launched or available for purchase.</p>
        <img src="../assets/img/card-farm-app.svg" alt="Conceptual illustration of farmland and farm-record categories. Not a live screenshot." width="1280" height="720" style="margin-top:24px;max-width:640px;border-radius:20px">
      </div>
    </section>
    """,
    "hub",
)


def _service_json_ld(name: str, description: str, path: str, price: str | None) -> str:
    offer = ""
    if price:
        offer = (
            ',\n    "offers": {'
            '\n      "@type": "Offer",'
            f'\n      "price": "{price}",'
            '\n      "priceCurrency": "USD",'
            '\n      "availability": "https://schema.org/PreOrder",'
            '\n      "url": "https://getamicor.com' + path + '"'
            "\n    }"
        )
    return (
        '<script type="application/ld+json">\n'
        "  {\n"
        '    "@context": "https://schema.org",\n'
        '    "@type": "Service",\n'
        f'    "name": "{name}",\n'
        f'    "description": "{description}",\n'
        '    "provider": {"@type": "Organization", "name": "AMICOR", "url": "https://getamicor.com/"},\n'
        '    "areaServed": "Worldwide"'
        f"{offer}\n"
        "  }\n"
        "</script>"
    )


def _commercial_service_body(
    *,
    kicker: str,
    heading: str,
    lede: str,
    price_label: str,
    deliverables: list[str],
    turnaround: str,
    demo: str,
    path: str,
    description: str,
    price: str | None,
) -> str:
    items = "".join(f"<li>{item}</li>" for item in deliverables)
    quote_offers = {
        "/website-assessment/": "website-assessment",
        "/spreadsheet-services/": "spreadsheet-services",
        "/workflow-assessment/": "workflow-assessment",
    }
    quote_offer = quote_offers.get(path)
    offer_query = f"&amp;offer={quote_offer}" if quote_offer else ""
    return f"""
    <section class="hero"><div class="wrap"><p class="kicker">{kicker}</p><h1>{heading}</h1><p class="lede">{lede}</p><p><strong>{price_label}</strong></p><div class="hero-actions"><a class="btn btn-primary" href="/early-access/?product=Business%20Services&amp;intent=quote{offer_query}">Request a quote</a><a class="btn btn-ghost" href="/samples/">See sample deliverables</a></div></div></section>
    <section class="section"><div class="wrap"><h2>What you receive</h2><ul>{items}</ul><p>Turnaround: {turnaround}. LIVE checkout stays off until the owner separately authorizes sales.</p></div></section>
    <section class="section"><div class="wrap"><h2>Service demonstration</h2><p>{demo}</p><p>Samples are fictional examples, not client case studies or testimonials.</p></div></section>
    <section class="section"><div class="wrap"><h2>How to start</h2><p>Send the goal, deadline, and non-sensitive inputs through the inquiry form. AMICOR confirms scope, deliverables, and acceptance criteria before work starts. Consent is required. No application fee is charged.</p></div></section>
    {_service_json_ld(heading, description, path, price)}
    """


add(
    "/commercial-services/",
    "commercial-services/index.html",
    "AMICOR Commercial Services — Website, Spreadsheet and Workflow Assessments",
    "Review proposed AMICOR website assessments, spreadsheet services, workflow assessments, and custom quotations. LIVE sales stay disabled.",
    "/business-services/",
    1,
    _commercial_service_body(
        kicker="Proposed commercial services",
        heading="Start with a scoped assessment.",
        lede="Choose a proposed website assessment, spreadsheet service, workflow assessment, or custom quotation. Prices are proposals until the owner authorizes sales.",
        price_label="$29 website assessment · $49 spreadsheet services · $99 workflow assessment · custom quotation",
        deliverables=[
            "Website assessment findings and a prioritized fix list",
            "Cleaned spreadsheet with a change log",
            "Workflow map, gap list, and improvement plan",
            "Custom quotation after scope review",
        ],
        turnaround="Confirmed after scope review",
        demo="A website assessment lists observed page issues. A spreadsheet service returns a cleaned file and change log. A workflow assessment returns a process map and next steps.",
        path="/commercial-services/",
        description="Proposed AMICOR commercial services with scoped deliverables and owner-gated sales.",
        price=None,
    )
    + '<section class="section"><div class="wrap"><h2>Proposed offers</h2><div class="grid grid-3"><article class="card"><h3>Website assessment</h3><p>$29 proposed. Findings for one public website.</p><a class="card-link" href="/website-assessment/">View website assessment</a></article><article class="card"><h3>Spreadsheet services</h3><p>$49 proposed. Cleanup, change log, and missing-value list.</p><a class="card-link" href="/spreadsheet-services/">View spreadsheet services</a></article><article class="card"><h3>Workflow assessment</h3><p>$99 proposed. Process map, gaps, and next steps.</p><a class="card-link" href="/workflow-assessment/">View workflow assessment</a></article></div><p><a href="/early-access/?product=Business%20Services&amp;intent=quote&amp;offer=custom-quotation">Custom quotation</a> is prepared after scope review.</p></div></section>',
)

add(
    "/website-assessment/",
    "website-assessment/index.html",
    "AMICOR Website Assessment — $29 Proposed Review",
    "Request a proposed $29 AMICOR website assessment with written findings and a prioritized fix list. LIVE sales stay disabled.",
    "/business-services/",
    1,
    _commercial_service_body(
        kicker="Proposed offer",
        heading="Website assessment",
        lede="A scoped review of one public website, with written findings you can act on.",
        price_label="$29 proposed",
        deliverables=["Written findings for one public website", "Prioritized fix list", "Owner-reviewed summary"],
        turnaround="3 business days after scope confirmation",
        demo="The demonstration output is a findings list: page title, broken internal link, missing description, and the recommended next step. It is a sample format, not a client result.",
        path="/website-assessment/",
        description="Proposed $29 website assessment with written findings and a prioritized fix list.",
        price="29.00",
    ),
)

add(
    "/spreadsheet-services/",
    "spreadsheet-services/index.html",
    "AMICOR Spreadsheet Services — $49 Proposed Cleanup",
    "Request proposed $49 AMICOR spreadsheet services: cleaned file, change log, and missing-value list. LIVE sales stay disabled.",
    "/business-services/",
    1,
    _commercial_service_body(
        kicker="Proposed offer",
        heading="Spreadsheet services",
        lede="Clean a spreadsheet or CSV and return a file your team can review.",
        price_label="$49 proposed",
        deliverables=["Cleaned spreadsheet or CSV", "Change log", "List of duplicates or missing values"],
        turnaround="4 business days after approved source files",
        demo="The demonstration output is a cleaned table plus a change log that names duplicates removed and blank required fields. It is a sample format, not a client result.",
        path="/spreadsheet-services/",
        description="Proposed $49 spreadsheet cleanup with a change log and missing-value list.",
        price="49.00",
    ),
)

add(
    "/workflow-assessment/",
    "workflow-assessment/index.html",
    "AMICOR Workflow Assessment — $99 Proposed Review",
    "Request a proposed $99 AMICOR workflow assessment with a process map, gap list, and improvement plan. LIVE sales stay disabled.",
    "/business-services/",
    1,
    _commercial_service_body(
        kicker="Proposed offer",
        heading="Workflow assessment",
        lede="Map one business process and receive a prioritized improvement plan.",
        price_label="$99 proposed",
        deliverables=["Current-state workflow map", "Gap list", "Prioritized improvement plan"],
        turnaround="5 business days after intake",
        demo="The demonstration output is a short process map from intake to delivery, a gap list, and three next steps. Implementation is quoted separately. It is a sample format, not a client result.",
        path="/workflow-assessment/",
        description="Proposed $99 workflow assessment with a process map and improvement plan.",
        price="99.00",
    ),
)


def main() -> None:
    from _refresh import apply
    apply(add, PAGES, PRODUCT_STATUS_TABLE)
    for item in PAGES:
        target = ROOT / str(item["filename"])
        target.parent.mkdir(parents=True, exist_ok=True)
        html = str(item["html"])
        # Preserve whitespace-normalized output on these two pages.
        if item["filename"] in ("nova-create/index.html", "farm-app/index.html"):
            html = "\n".join(line.rstrip() for line in html.splitlines()) + "\n"
        target.write_text(html, encoding="utf-8")

    routes = [
        "/business-services/", "/ask-nova/", "/nova-operations/", "/samples/", "/company-profile/",
        "/commercial-services/", "/website-assessment/", "/spreadsheet-services/", "/workflow-assessment/",
        "/nova-growth/",
        "/",
        "/products/",
        "/launch-status/",
        "/solutions/",
        "/pricing/",
        "/resources/",
        "/health/",
        "/deliver/",
        "/technologies/",
        "/technologies/autonomous-operations-agent/",
        "/work-revenue/",
        "/nova-today/",
        "/nova-create/",
        "/nova-snap/",
        "/lifesaver/",
        "/home-hub/",
        "/farm-app/",
        "/about/",
        "/signin/",
        "/early-access/",
        "/contact/",
        "/privacy/",
        "/terms/",
        "/software-terms/",
        "/accessibility/",
        "/nova-growth/",
    ]
    sitemap = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for route in routes:
        sitemap.extend(["  <url>", f"    <loc>{ORIGIN}{route}</loc>", "  </url>"])
    sitemap.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(sitemap) + "\n", encoding="utf-8")
    (ROOT / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {ORIGIN}/sitemap.xml\n",
        encoding="utf-8",
    )
    (ROOT / "404.html").write_text(
        page(
            path="/404.html",
            title="Page not found — AMICOR",
            description="The requested AMICOR page was not found.",
            current="/",
            depth=0,
            body='<section class="hero"><div class="wrap"><h1>Page not found</h1><p class="lede">That address is not part of the AMICOR public site.</p><a class="btn btn-primary" href="/">Return home</a></div></section>',
            robots="noindex, nofollow",
            prefix="/",
        ),
        encoding="utf-8",
    )
    print(f"Wrote {len(PAGES)} pages")


if __name__ == "__main__":
    main()
