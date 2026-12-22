"""October public-site refresh: services first, with verified AMICOR AI entry points."""
from html import escape

from catalog import (
    COMMUNICATIONS_WORKSPACE,
    PRODUCTS,
    cross_links,
    inquiry_options,
    service_cards,
    visual_grid,
)

APP = 'https://amicor-health-isf-py.onrender.com'
LOGIN = APP + '/nova?signin=1'
AGENT = APP + '/nova/anonymous-agent'
CREATIVE = APP + '/nova/creative'
SIGNUP = APP + '/nova/signup'


def apply(add, pages, status_table):
    def replace(route, title, description, body):
        filename = 'index.html' if route == '/' else route.strip('/') + '/index.html'
        pages[:] = [p for p in pages if p['filename'] != filename]
        add(route, filename, title, description, route, route.count('/') - 1, body)

    def hero(kicker, title, text, actions=''):
        return f'<section class="hero"><div class="wrap"><p class="kicker">{kicker}</p><h1>{title}</h1><p class="lede">{text}</p><div class="hero-actions">{actions}</div></div></section>'

    def button(url, label, primary=True):
        return f'<a class="btn {"btn-primary" if primary else "btn-ghost"}" href="{escape(url, quote=True)}">{label}</a>'

    def section(title, body):
        return f'<section class="section"><div class="wrap"><h2>{title}</h2>{body}</div></section>'

    def card(title, text, url, label='Learn more'):
        return f'<article class="card"><h3>{title}</h3><p>{text}</p><a class="card-link" href="{escape(url, quote=True)}">{label}</a></article>'

    def pictured(title, text, url, art, alt, label='Learn more', eager=False, prefix=''):
        loading = 'eager' if eager else 'lazy'
        return (
            '<article class="card"><div class="card-visual">'
            f'<img loading="{loading}" decoding="async" width="1280" height="720" src="{prefix}assets/img/{art}" alt="{escape(alt)}">'
            f'</div><h3>{title}</h3><p>{text}</p><a class="card-link" href="{escape(url, quote=True)}">{label}</a></article>'
        )

    text_service_cards = '<div class="grid grid-3">' + ''.join([
        card('Research &amp; reports', 'Public-source research, cited findings, document preparation, and concise reports you can review.', '/business-services/'),
        card('Data &amp; administrative support', 'Spreadsheet cleanup, task registers, document organization, and customer-support drafts.', '/business-services/'),
        card('CRM &amp; workflow assessment', 'Map your current process, identify gaps, and build a prioritized improvement plan.', '/business-services/'),
    ]) + '</div>'
    home_service_cards = service_cards('')

    plans = "<section class=\"section\" id=\"plans\"><div class=\"wrap\"><h2>Choose your Operations plan</h2><p>Four paid packages, plus a free scope check. Prices are in USD; any applicable tax and terms will be confirmed before payment.</p><div class=\"price-grid\"><article class=\"card\"><h3>Starter Plan</h3><p><strong>$9.99/month</strong></p><p>Self-service workspace, checklist planning, three business templates and guidance. No managed tasks; planning is not saved.</p><a class=\"card-link\" data-operations-package=\"starter\" href=\"https://nova-operations-checkout-sandbox.onrender.com/nova/operations/customer?signin=1&amp;operations_package=starter\">Sign in to purchase</a></article><article class=\"card\"><h3>Starter Task</h3><p><strong>$49 one-time</strong></p><p>One small scoped digital business task, reviewed deliverable and private delivery.</p><a class=\"card-link\" data-operations-package=\"starter_49\" href=\"https://nova-operations-checkout-sandbox.onrender.com/nova/operations/customer?signin=1&amp;operations_package=starter_49\">Sign in to purchase</a></article><article class=\"card\"><h3>Launch Operations</h3><p><strong>$99/month</strong></p><p>Up to three scoped managed tasks per paid subscription month, with review and delivery.</p><a class=\"card-link\" data-operations-package=\"launch_99\" href=\"https://nova-operations-checkout-sandbox.onrender.com/nova/operations/customer?signin=1&amp;operations_package=launch_99\">Sign in to purchase</a></article><article class=\"card\"><h3>Business Operations</h3><p><strong>$299/month</strong></p><p>Up to ten scoped managed tasks per paid subscription month, with priority support triage and reviewed delivery.</p><a class=\"card-link\" data-operations-package=\"business_299\" href=\"https://nova-operations-checkout-sandbox.onrender.com/nova/operations/customer?signin=1&amp;operations_package=business_299\">Sign in to purchase</a></article></div><p><a class=\"btn btn-ghost\" href=\"/early-access/?product=AMICOR%20Operations%20Agent&amp;intent=quote\">Request a free scope check</a></p><p class=\"notice\"><strong>Availability:</strong> All four paid packages are available. Sign in to purchase the $9.99, $49, $99 or $299 package through authenticated Operations checkout. There is no free trial. Managed work is subject to scope review. No media-provider credits or complex projects are included. <a href=\"/launch-status/\">Product status</a> · <a href=\"/software-terms/\">Software terms</a>.</p></div></section>"

    quote_url = '/early-access/?product=Business%20Services&intent=quote'
    project_brief = (
        '<p>Tell us the result you need, approximate volume, deadline, and preferred file format. '
        'Start with a short description; share files only after we agree on a suitable way to receive them.</p>'
        '<p>We confirm the supported scope, deliverables, price, and review process before work begins.</p>'
        + button(quote_url, 'Request a Project Quote')
        + ' ' + button('/samples/', 'View Sample Deliverables', False)
    )


    replace('/', 'AMICOR — AMICOR AI Tools and Human-Reviewed Business Support',
        'Explore AMICOR AI software previews and AI-assisted business research, admin, CRM and workflow support from Minnesota.',
        hero('AMICOR · Minnesota, USA', 'Business support and practical AMICOR AI tools.',
             'Get human-reviewed research and data support, or explore our working software previews. VoiceLedger Pro is free to try; CFSS is fictional-data evaluation only; AMICOR Growth Agent is commercially available with $49 website audit and $99/month marketing checkout.',
             button('https://voiceledger-pro-staging-v15.onrender.com/', 'Try VoiceLedger Free') + button('/products/', 'Explore AMICOR Products', False) + button(quote_url, 'Request a Project Quote', False))
        + "<section class=\"section\" id=\"software-start\"><div class=\"wrap\"><h2>Get started with AMICOR software</h2><p>Explore tools you can try today and purchase Growth offers when you are ready.</p><div class=\"grid grid-3\"><article class=\"card\"><h3>Start with VoiceLedger</h3><p><strong>Working free preview.</strong> Record income, business mileage and expenses locally, then export your entries.</p><a class=\"card-link\" href=\"https://voiceledger-pro-staging-v15.onrender.com/\">Try VoiceLedger Free</a></article><article class=\"card\"><h3>Explore CFSS budget planning</h3><p><strong>Fictional-data evaluation only.</strong> Explore Minnesota CFSS budget planning scenarios; independent program review pending.</p><a class=\"card-link\" href=\"https://deploy-preview-564--grand-beignet-6447ea.netlify.app/cfss-copilot/\">Explore CFSS Demo</a></article><article class=\"card\"><h3>Buy Growth offers</h3><p><strong>Commercially Available.</strong> Website Audit — $49 one-time. Monthly Marketing — $99/month. Owner-approved outreach only; unrestricted automatic outreach stays off.</p><a class=\"card-link\" href=\"https://nova-growth-pilot.apps.grok.bot/?offer=growth_website_audit_49\">Purchase website audit</a><br><a class=\"card-link\" href=\"https://nova-growth-pilot.apps.grok.bot/?offer=growth_monthly_marketing_99\">Purchase monthly marketing</a><br><a class=\"card-link\" href=\"/signin/\">Sign in</a> · <a class=\"card-link\" href=\"/nova-growth/\">Growth offers</a></article></div><p><a href=\"/products/\">Browse all AMICOR products</a> · <a href=\"/launch-status/\">Review current product readiness</a></p></div></section>"
        + '<section class="section" id="customer-work"><div class="wrap"><h2>Bring us the work that slows you down</h2><p>These are business services, not catalog products.</p>' + home_service_cards + '</div></section>'
        + section('See how a task becomes a deliverable', '<div class="grid grid-3"><article class="card"><h3>1. Define the result</h3><p>Share your goal, inputs, deadline, and acceptance criteria.</p></article><article class="card"><h3>2. Prepare &amp; review</h3><p>AMICOR checks the scope. AMICOR AI assists with supported work, and a person reviews the output.</p></article><article class="card"><h3>3. Deliver the work</h3><p>Receive the agreed materials with sources, assumptions, and next steps where relevant.</p></article></div>')
        + section('Evaluate before you commit', button(AGENT, 'Run the Interactive Demo') + ' ' + button('/samples/', 'View Sample Deliverables', False) + '<p>The app demo illustrates a lead workflow. It does not contact customers or change a live CRM. Samples are fictional examples, not client case studies.</p>')
        + section('Have a project in mind?', project_brief)
        + '<section class="section" id="home-products"><div class="wrap"><h2>Products</h2><p>Explore AMICOR AI tools and see the availability of each product.</p>' + visual_grid('', grid_id='home-product-catalog') + '<p>Existing customer? <a href="/signin/">Sign in to your AMICOR AI account</a>. New customer? <a href="/pricing/#plans">Compare paid Operations plans</a>. The full status table is on the <a href="/products/">product catalog</a>.</p></div></section>'
        + section('Future AMICOR initiatives', '<p>AMICOR Health, local delivery, Lifesaver, and connected hardware are included once in the product cards above. They are not live services on this page.</p>'))

    replace('/solutions/', 'AMICOR Solutions — Research, Data Cleanup and Workflow Support',
        'Get help with research reports, spreadsheet cleanup, documentation, and workflow assessment. Review sample deliverables and request a scoped project quote.',
        hero('Business solutions', 'A clear deliverable.<br>A manageable first project.',
             'Bring a research question, a spreadsheet that needs organizing, or a process that needs documenting. AMICOR combines AI-assisted preparation with human review.',
             button(quote_url, 'Request a Project Quote') + button('/samples/', 'View Sample Deliverables', False))
        + section('Choose the result you need', '<div class="grid grid-3">'
            + card('Research you can check', 'Public-source findings, source links, a comparison, and a concise report with assumptions and open questions.', '/samples/', 'See sample deliverables')
            + card('Data you can work with', 'A cleaned spreadsheet or CSV, a record of changes, and a list of duplicates or missing values for review.', '/business-services/', 'Explore data support')
            + card('A process your team can follow', 'A workflow map, checklist or procedure, and prioritized next steps based on your approved inputs.', '/business-services/', 'Explore workflow support')
            + '</div>')
        + section('Start with one defined project', project_brief)
        + section('Know what you are reviewing', '<p>Sample deliverables are fictional demonstrations, not client case studies. Your project scope sets the inputs, output format, deadline, and acceptance criteria. AI-assisted work is reviewed before delivery.</p>')
        + section('Prefer to explore AMICOR AI software?', '<p>Try the interactive lead-workflow demo, or explore the product catalog for current availability.</p>'
            + button(AGENT, 'Run the Interactive Demo') + button('/products/', 'Explore AMICOR Products', False)))

    replace('/business-services/', 'AMICOR Business Services — Research, Data and CRM Support',
        'Request scoped research, administrative support, data cleanup, documentation, and CRM workflow assessment from AMICOR.',
        hero('Business Services', 'Turn a backlog into useful work.', 'Bring a defined project or recurring digital task. We agree on the deliverables and review process before work starts.', button('/early-access/?product=Business%20Services&intent=quote', 'Request a Project Quote') + button('/samples/', 'See Samples', False))
        + section('What we can prepare', text_service_cards + '<div class="grid grid-3">' + card('Documentation &amp; SOPs', 'Process guides, checklists, report formatting, and structured task or deadline tracking.', '/samples/') + card('Proposal &amp; RFP support', 'Organize requirements, prepare a response outline, and track missing inputs for owner review.', '/samples/') + card('Customer-support operations', 'Triage categories, response drafts, follow-up registers, and escalation workflows.', '/nova-operations/') + '</div>')
        + section('CRM assessment &amp; strategic planning', '<p>A scoped assessment can include stakeholder questions, a current-state workflow map, data-quality findings, options for improvement, a prioritized roadmap, and an executive readout. Software implementation and integrations are scoped separately.</p>')
        + section('How we scope your project', '<p>Tell us the outcome, source materials, approximate volume, deadline, and required output format. We confirm feasibility, access, price, and acceptance criteria before accepting the work.</p><p>AI use is disclosed. Work uses public or client-approved materials in an agreed environment. Licensed advice, clinical services, and regulated filings require appropriately qualified professionals.</p>')
        + section('For procurement and partner teams', button('/company-profile/', 'View Company Profile') + ' ' + '<a class="btn btn-ghost" href="/company-profile/index.html" download="AMICOR-Company-Profile.html">Download Profile HTML</a>'))

    replace('/ask-nova/', 'Ask AMICOR — AMICOR AI Assistant', 'Explore Ask AMICOR for research, ideas and drafts in your AMICOR AI account.',
        hero('AMICOR AI software', 'Ask AMICOR', 'Get help researching questions, organizing information, and preparing drafts you can review.', button(LOGIN, 'Open Ask AMICOR') + button(SIGNUP, 'Create an AMICOR AI Account', False))
        + section('Start with a practical question', '<div class="grid grid-3"><article class="card"><h3>Research</h3><p>Ask for a comparison or a source-backed research outline. Check the cited sources before relying on the answer.</p></article><article class="card"><h3>Draft</h3><p>Prepare email, report, checklist, and planning drafts from information you provide.</p></article><article class="card"><h3>Organize</h3><p>Break a project into tasks, questions, and next steps.</p></article></div><p>Account access and available tools depend on your plan. Sign-in is currently required for AMICOR AI.</p>'))

    operations = hero('AMICOR AI software', 'AMICOR Operations Agent', 'Supported digital operations with scope checks and human review. Explore the demo or submit a business task.', button(AGENT, 'Open Operations Agent') + button('#plans', 'Compare Operations Plans', False))
    operations += section('Supported work', text_service_cards + '<p>Administrative operations, research, spreadsheets, documentation, customer-support preparation, workflow support, and proposal organization are listed in the app. Supported work stays within the approved engagement.</p>')
    operations += plans
    operations += section('Try the lead-workflow demo', '<p>Enter a sample inquiry in the public app and see how AMICOR AI organizes work for owner review. The demo is a sandbox and does not send email, update a CRM, or charge money.</p>' + button(AGENT, 'Run the Interactive Demo'))
    replace('/nova-operations/', 'AMICOR Operations Agent — AMICOR Business Support', 'Compare AMICOR Operations Agent packages: $9.99/month, $49 once, $99/month and $299/month. Sign in to purchase or request a free scope check.', operations)
    replace('/technologies/autonomous-operations-agent/', 'AMICOR Operations Agent — canonical page', 'Autonomous Operations Agent is an earlier name for AMICOR Operations Agent, not a second product.',
        hero('Earlier name', 'Not a separate product.', 'Autonomous Operations Agent is an earlier name for AMICOR Operations Agent. Pricing and the product description live on the canonical page.', button('/nova-operations/', 'Open AMICOR Operations Agent')))
    replace('/pricing/', 'AMICOR AI Pricing and Project Quotes', 'Compare four AMICOR Operations packages: $9.99/month, $49 once, $99/month and $299/month. Sign in to purchase or request a free scope check.',
        hero('Pricing', 'Start small. Scope the work clearly.', 'Explore AMICOR AI before choosing a task or recurring support plan.', button('#plans', 'Compare Operations Plans') + button('/early-access/?product=Business%20Services&intent=quote', 'Request a Project Quote', False)) + plans + section('Larger projects', '<p>Research projects, CRM assessments, custom workflow design, and other complex engagements receive a separate quote based on scope and deliverables.</p>'))
    replace('/signin/', 'Sign In to AMICOR AI', 'Use your existing AMICOR AI account or create an account. Operations paid plans have no free trial.',
        hero('Your AMICOR AI account', 'Welcome back.', 'Continue to the AMICOR AI app to sign in with your existing account.', button(LOGIN, 'Sign In to AMICOR AI') + button(SIGNUP, 'Create an Account', False)) + section('One account, your AMICOR workspace', '<p>Use your account for Ask AMICOR and the Operations Agent. Product and module access depend on your plan. Creative Studio requires sign-in and enabled capabilities.</p>'))
    replace('/nova-create/', 'AMICOR Creative Studio — $49 thirty-second commercial', 'Buy a $49 AMICOR-branded 30-second Creative Studio commercial. Scripts, storyboards, and staged media tools stay in the signed-in Studio.',
        '<section class="hero"><div class="wrap"><p class="kicker">AMICOR software · Commercial offer</p><h1>AMICOR Creative Studio</h1><p class="lede">Order a $49 AMICOR-branded 30-second walking commercial, or use the Studio to plan scripts, captions, storyboards, and staged assets. AMICOR Creative Studio is not a separate product.</p><div class="hero-actions"><a class="btn btn-primary" href="https://amicor-health-isf-py.onrender.com/nova/creative">Open Studio checkout</a><a class="btn btn-ghost" href="/early-access/?product=AMICOR%20Creative%20Studio&amp;intent=demo">Request a Demo</a></div></div></section>'
        + '<section class="section"><div class="wrap">'
        + '<div class="notice" role="note"><strong>Availability:</strong> The 30-second commercial is <strong>$49 one-time</strong> through signed-in Creative Studio checkout. LIVE Stripe billing stays owner-gated on the production host until explicitly enabled. Paid Genova / FAL / Kling / D-ID generation and public ad publish remain <strong>off</strong>. Starting checkout does not purchase provider credits.</div>'
        + '<h2>Commercial offer</h2><div class="grid grid-3">'
        + '<article class="card" id="studio-commercial-49"><h3>30-second commercial</h3><p><strong>$49 one-time</strong></p><p>AMICOR-branded walking commercial with narration, captions, and receipt after paid checkout reconciles in Studio.</p><p><a class="btn btn-primary" href="https://amicor-health-isf-py.onrender.com/nova/creative">Purchase in Studio</a></p></article>'
        + '<article class="card"><h3>What you get</h3><p>Up to 30 seconds H.264/AAC MP4 on the local walking-commercial path, job status, and a Studio receipt. Internal render-cost ceiling remains tracked separately from the customer price.</p></article>'
        + '<article class="card"><h3>What stays off</h3><p>Automatic billing, third-party vendor checkout, unrestricted paid video generation, and changes to the approved 60-second demo commercial.</p></article>'
        + '</div><h2>Plan, create, review</h2><div class="grid grid-3"><article class="card"><h3>Content planning</h3><p>Build a brief, script, caption, and storyboard around your audience and goal.</p></article><article class="card"><h3>Media generation</h3><p>Image, video, and voice tools depend on configured providers, account permissions, and credits.</p></article><article class="card"><h3>Review &amp; export</h3><p>Review available outputs before publishing. Generation and exports may fail when providers or budgets are unavailable.</p></article></div>'
        + '<p>Purchases are subject to AMICOR <a href="/software-terms/">software terms</a> and <a href="/privacy/">privacy</a> practices.</p>'
        + '</div></section>')

    visual_cards = visual_grid('../', eager=True)
    catalog = hero('Products', 'Explore AMICOR products.', 'One catalog card per product. Business services stay on their own page.') + section('Our products', '<p>Services such as research, data cleanup, and CRM assessment are not repeated here.</p>' + visual_cards) + section('Product status', status_table)
    replace('/products/', 'AMICOR Products — AMICOR AI and Future Initiatives', 'Explore AMICOR AI tools, AMICOR Snap, Casting, Creative Studio and future concepts.', catalog)
    snap = next(product for product in PRODUCTS if product['id'] == 'nova-snap')
    snap_body = hero('In development', 'AMICOR Snap', 'Signed-in messages, saved drafts, and local calendar notes. Live phone calling and video calling are not available.', button('/early-access/?product=AMICOR%20Snap', 'Request early access') + button(COMMUNICATIONS_WORKSPACE, 'Open the communications workspace', False))
    snap_body += section('What exists today', '<p>The signed-in AMICOR Communications workspace can list messages, save email drafts, and keep local calendar entries and contacts. External email send is disabled. AMICOR Today refuses call placement. This page does not claim that a call can be placed.</p><img loading="eager" decoding="async" width="1280" height="720" src="../assets/img/' + snap['art'] + '" alt="' + escape(snap['alt']) + '">')
    snap_body += section('What AMICOR Snap is not', '<p>AMICOR Snap is not Synapse Meeting. Video meetings are not offered on this page. AMICOR Snap is not a camera and it is not AMICOR Casting &amp; Auditions.</p>')
    replace('/nova-snap/', 'AMICOR Snap — Communications', 'AMICOR Snap is the AMICOR communications product for signed-in messages and drafts. Live calling is not available.', snap_body)
    replace('/technologies/', 'AMICOR Technologies — AMICOR AI Software', 'Ask AMICOR, Operations Agent, AMICOR Snap and Creative Studio software from AMICOR.', hero('AMICOR Technologies', 'Tools for everyday business work.', 'AMICOR AI brings questions, supported digital tasks, communications drafts, and creative preparation into an AI-assisted workspace. Catalog cards live on the products page.') + section('Explore AMICOR AI', cross_links(group='software', label='AMICOR AI software pages')))
    replace('/about/', 'About AMICOR — Minnesota Business and Technology', 'Learn about AMICOR, founder Saye Monibah, and our approach to supervised business support.',
        hero('About AMICOR', 'Built around practical work.', 'AMICOR is a Minnesota business developing AMICOR AI software and offering scoped, AI-assisted digital operations support.') + section('Founder', '<p>Saye Monibah founded AMICOR to help businesses organize work and reduce administrative friction. AMICOR AI supports preparation; people define the scope, review the work, and control external handoffs.</p>') + section('Our approach', '<div class="grid grid-3"><article class="card"><h3>Clear scope</h3><p>Agree on the deliverable, inputs, deadline, and acceptance criteria.</p></article><article class="card"><h3>Human review</h3><p>Review AI-assisted output, sources, assumptions, and decisions before delivery.</p></article><article class="card"><h3>Truthful availability</h3><p>Keep available services, supervised software, and future initiatives clearly described.</p></article></div>') + section('Company information', '<p>Public brand: AMICOR. Location: Minnesota, United States. Contact: <a href="mailto:info@getamicor.com">info@getamicor.com</a>.</p><p>The existing website identifies the business as AMICOR HEALTH ISF LLC. Procurement documents use the legal entity details verified for the engagement.</p>' + button('/company-profile/', 'View Company Profile')))
    replace('/contact/', 'Contact AMICOR — Projects, Demos and Partnerships', 'Contact AMICOR about business services, AMICOR AI demos or partnerships.',
        hero('Contact', 'What would you like help with?', 'Choose the inquiry that fits your goal, or email info@getamicor.com.') + section('Start a conversation', '<div class="grid grid-3">' + card('A project or recurring work', 'Tell us the outcome, deadline, and approximate volume.', '/early-access/?product=Business%20Services&intent=quote', 'Request a Project Quote') + card('An AMICOR AI demonstration', 'Ask about supported workflows and account access.', '/early-access/?product=AMICOR%20Operations%20Agent&intent=demo', 'Request a Demo') + card('A partnership', 'Discuss procurement, collaboration, or product review.', '/early-access/?product=Partnership', 'Contact Partnerships') + '</div><p>Email: <a href="mailto:info@getamicor.com">info@getamicor.com</a>. Please keep initial inquiries free of medical records, account credentials, and other sensitive information.</p>'))

    sample_body = hero('Sample deliverables', 'See the shape of the work.', 'These fictional examples show possible output formats. They are not completed client projects or testimonials.')
    sample_body += section('Research register', '<div class="table-wrap"><table><thead><tr><th>Question</th><th>Source to review</th><th>Finding</th><th>Next step</th></tr></thead><tbody><tr><td>Does an opportunity allow remote delivery?</td><td>Client-provided tender, section 4</td><td>Example: delivery model needs clarification</td><td>Ask the buyer before preparing the response</td></tr><tr><td>Which documents are required?</td><td>Client-provided checklist</td><td>Example: two supporting documents are missing</td><td>Assign an owner and due date</td></tr></tbody></table></div>')
    sample_body += section('CRM assessment outline', '<ol><li>Stakeholder needs and current workflow</li><li>Data sources, duplicates, and handoff gaps</li><li>Options, assumptions, and implementation dependencies</li><li>Prioritized recommendations and acceptance criteria</li><li>Executive summary and next-step roadmap</li></ol>')
    sample_body += section('Task &amp; follow-up register', '<div class="table-wrap"><table><thead><tr><th>Task</th><th>Owner</th><th>Status</th><th>Review needed</th></tr></thead><tbody><tr><td>Clean duplicate inquiry rows</td><td>Project coordinator</td><td>Draft prepared</td><td>Confirm merge rules</td></tr><tr><td>Prepare customer response</td><td>Business owner</td><td>Awaiting approval</td><td>Approve wording before sending</td></tr></tbody></table></div>')
    sample_body += section('Explore a working demonstration', '<p>The public Operations Agent demo lets you enter a sample lead and inspect the structured result.</p>' + button(AGENT, 'Open the Demo'))
    replace('/samples/', 'AMICOR Sample Deliverables — Research, CRM and Task Registers', 'Fictional examples of AMICOR research, CRM assessment and operations deliverables.', sample_body)
    profile = hero('Company profile · October 2026', 'AMICOR', 'Minnesota-based business services and AMICOR AI software. Founder: Saye Monibah.')
    profile += section('Core capabilities', '<ul><li>Public-source research and cited reports</li><li>Spreadsheet cleanup and data organization</li><li>Administrative support and document preparation</li><li>CRM and workflow assessment</li><li>SOPs, task registers, and proposal organization</li><li>Creative briefs, scripts, captions, and storyboards</li></ul>')
    profile += section('Delivery approach', '<p>Remote, scoped engagements using public or client-approved inputs. AI-assisted preparation with human review. Deliverables, access, deadlines, and acceptance criteria are agreed before work begins.</p>')
    profile += section('Company &amp; contact', '<p>Public brand: AMICOR. Founder: Saye Monibah. Location: Minnesota, USA.</p><p>Website: <a href="https://getamicor.com/">getamicor.com</a><br>Email: <a href="mailto:info@getamicor.com">info@getamicor.com</a></p><p>Legal entity identifiers, registration status, insurance, references, and contract-specific qualifications are supplied only after verification. This profile makes no claim of federal past performance, certifications, awarded contracts, or guaranteed outcomes.</p><p><button class="btn btn-primary" type="button" data-print>Print / Save as PDF</button> <a class="btn btn-ghost" href="/company-profile/index.html" download="AMICOR-Company-Profile.html">Download HTML Profile</a></p>')
    replace('/company-profile/', 'AMICOR Company Profile — Business Services and AMICOR AI', 'AMICOR company capabilities, delivery approach and business contact details.', profile)

    # Keep the existing validated form and storage path, but make inquiry options explicit.
    for p in pages:
        if p['filename'] == 'early-access/index.html':
            html = p['html'].replace('Tell us what you want to explore.', 'Tell us what you need.').replace('Partners / Early Access', 'Projects / Demos / Partnerships').replace('Interested product', 'What is your inquiry about?').replace('This form is for customers, partners, insurers, reviewers, and advisors. A success message appears only after AMICOR’s lead store accepts the request. Do not submit medical records or other sensitive health information.', 'Tell us your goal and the outcome you need. For a project quote, include the deadline, approximate volume, and preferred deliverable. Do not submit medical records, passwords, or other sensitive information.').replace('Privacy Policy</a> draft', 'Privacy Policy</a>')
            start = html.find('<select name="product" id="product" required>')
            end = html.find('</select>', start)
            if start == -1 or end == -1:
                raise RuntimeError('Early Access product select is missing')
            html = html[:start] + '<select name="product" id="product" required><option value="">Select</option>' + inquiry_options() + html[end:]
            p['html'] = html
        if p['filename'] == 'resources/index.html':
            p['html'] = p['html'].replace('<h1>Public information only.</h1>', '<h1>Explore AMICOR resources.</h1>').replace('These links stay on the AMICOR public website. They are not internal admin tools.', 'Review our company profile, sample deliverables, product information, and policies.').replace('<article class="card"><h3>Technologies</h3>', '<article class="card"><h3>Company Profile</h3><p>Capabilities, delivery approach, and contact details.</p><a class="card-link" href="/company-profile/">View profile</a></article><article class="card"><h3>Sample Deliverables</h3><p>Fictional research, CRM, and task-register examples.</p><a class="card-link" href="/samples/">View samples</a></article><article class="card"><h3>Technologies</h3>')
