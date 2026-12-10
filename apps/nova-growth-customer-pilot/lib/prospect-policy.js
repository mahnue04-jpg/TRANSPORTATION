/**
 * Prospect classification + permitted public discovery catalog.
 * No paid APIs / scrapers — curated allowlisted public-directory samples only.
 * Each genuine sample cites an original public business source URL for verification.
 * Contact emails are limited to addresses published on those public sources.
 */

const JORDAN_DEMO_NAMES = new Set(["jordan lee", "jordan demo", "jordan studio"]);
const JORDAN_DEMO_EMAILS = new Set([
  "jordan@business.example",
  "jordan@example.com",
  "jordan@example.invalid",
  "jordan.lee@example.com",
]);
const JORDAN_DEMO_COMPANIES = new Set(["jordan studio", "jordan demo", "jordan llc demo"]);

/** Placeholder / reserved domains that must never count as contactable. */
const PLACEHOLDER_EMAIL_RE =
  /@(?:[^@]+\.)?(?:example|invalid|test|localhost)(?:\.|$)|@example\.com$/i;

/**
 * True when the address is a reserved/placeholder mailbox
 * (example.com, *.example, *.invalid, *.test, etc.).
 */
export function isPlaceholderEmail(email = "") {
  const e = String(email || "").trim().toLowerCase();
  if (!e || !e.includes("@")) return true;
  if (PLACEHOLDER_EMAIL_RE.test(e)) return true;
  const domain = e.split("@").pop() || "";
  if (domain === "example.com" || domain.endsWith(".example") || domain.endsWith(".invalid")) {
    return true;
  }
  return false;
}

/** Known UI placeholders that must never count as genuine prospects. */
export function isJordanDemoProspect({ name = "", email = "", company = "" } = {}) {
  const n = String(name || "").trim().toLowerCase();
  const e = String(email || "").trim().toLowerCase();
  const c = String(company || "").trim().toLowerCase();
  if (JORDAN_DEMO_NAMES.has(n)) return true;
  if (JORDAN_DEMO_EMAILS.has(e)) return true;
  if (c && JORDAN_DEMO_COMPANIES.has(c)) return true;
  // Heuristic: any jordan*@*.example / jordan* demo company leakage.
  if (e.startsWith("jordan") && (e.endsWith(".example") || e.endsWith(".invalid") || e.endsWith("@example.com"))) {
    return true;
  }
  if (/\bjordan\b/.test(n) && /\bdemo\b/.test(n + " " + c)) return true;
  return false;
}

/**
 * Permitted public-directory businesses matching AMICOR Growth commercial services
 * (website audit + monthly marketing) for Minnesota health/transit operators.
 * Emails are published on the cited public_source_url pages.
 */
export const PERMITTED_PUBLIC_PROSPECTS = Object.freeze([
  {
    id: "pp_mn_mayo_clinic_public",
    name: "Mayo Clinic News Bureau",
    email: "newsbureau@mayo.edu",
    company: "Mayo Clinic (Rochester)",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "Mayo Clinic — published media contact",
    public_source_url: "https://www.mayoclinic.org/about-this-site/contacts",
    public_source_domain: "mayoclinic.org",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
  {
    id: "pp_mn_hennepin_health_public",
    name: "Hennepin Healthcare Public Relations",
    email: "media@hcmed.org",
    company: "Hennepin Healthcare",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "Hennepin Healthcare — published newsroom contact",
    public_source_url: "https://www.hennepinhealthcare.org/newsroom/contact-newsroom",
    public_source_domain: "hennepinhealthcare.org",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
  {
    id: "pp_mn_metro_transit_public",
    name: "Metro Transit Customer Experience",
    email: "comments@metrotransit.org",
    company: "Metro Transit",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "Metro Transit — published customer support contact",
    public_source_url: "https://www.metrotransit.org/contact-us/",
    public_source_domain: "metrotransit.org",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
  {
    id: "pp_mn_msp_airport_public",
    name: "MAC Strategic Communications",
    email: "jeff.lea@mspmac.org",
    company: "Minneapolis–Saint Paul International Airport (MAC)",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "MSP Airport — published media contact",
    public_source_url: "https://www.mspairport.com/news-and-media",
    public_source_domain: "mspairport.com",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
]);

export function listPermittedPublicProspects() {
  return PERMITTED_PUBLIC_PROSPECTS.map((row) => ({ ...row, is_synthetic: false }));
}

export function findPublicProspectById(prospectId) {
  return PERMITTED_PUBLIC_PROSPECTS.find((row) => row.id === prospectId) || null;
}

export function findPublicProspectByEmail(email) {
  const e = String(email || "").trim().toLowerCase();
  return PERMITTED_PUBLIC_PROSPECTS.find((row) => row.email.toLowerCase() === e) || null;
}

/**
 * Verify a lead/prospect fingerprint against the curated public source catalog.
 * Does not fetch remote pages (no spend / no egress dependency) — matches frozen
 * catalog metadata that cites the original public business URL.
 */
export function verifyAgainstPublicSource({
  name = "",
  email = "",
  company = "",
  publicSourceId = "",
  publicSourceUrl = "",
} = {}) {
  const byId = publicSourceId ? findPublicProspectById(publicSourceId) : null;
  const byEmail = findPublicProspectByEmail(email);
  const catalog = byId || byEmail;
  if (!catalog) {
    return {
      verified: false,
      reason: "not_in_permitted_public_catalog",
      public_source_url: null,
      public_source_id: null,
      organization_verified: false,
      business_contact_verified: false,
    };
  }
  if (isJordanDemoProspect({ name, email, company })) {
    return {
      verified: false,
      reason: "jordan_demo_fictional",
      public_source_url: catalog.public_source_url,
      public_source_id: catalog.id,
      organization_verified: false,
      business_contact_verified: false,
    };
  }
  const nameOk = String(name || "").trim().toLowerCase() === catalog.name.toLowerCase();
  const emailOk = String(email || "").trim().toLowerCase() === catalog.email.toLowerCase();
  const companyOk = String(company || "").trim().toLowerCase() === catalog.company.toLowerCase();
  const urlOk = !publicSourceUrl
    || String(publicSourceUrl).trim().toLowerCase() === catalog.public_source_url.toLowerCase();
  const idOk = !publicSourceId || publicSourceId === catalog.id;
  if (!(nameOk && emailOk && companyOk && urlOk && idOk)) {
    return {
      verified: false,
      reason: "fingerprint_mismatch",
      public_source_url: catalog.public_source_url,
      public_source_id: catalog.id,
      organization_verified: false,
      business_contact_verified: false,
      expected: {
        name: catalog.name,
        email: catalog.email,
        company: catalog.company,
        public_source_url: catalog.public_source_url,
      },
    };
  }
  const placeholder = isPlaceholderEmail(email);
  const contactPublished = Boolean(catalog.contact_email_published) && !placeholder;
  return {
    verified: true,
    reason: "catalog_fingerprint_match",
    public_source_id: catalog.id,
    public_source_url: catalog.public_source_url,
    public_source_domain: catalog.public_source_domain,
    public_source_label: catalog.public_source_label,
    verification_method: "frozen_public_source_catalog",
    organization_verified: true,
    business_contact_verified: contactPublished,
    contact_email_published: contactPublished,
    commercial_fit: [...(catalog.commercial_fit || [])],
    placeholder_email: placeholder,
  };
}

export function resolveSyntheticFlag({ name, email, company, source, isSynthetic }) {
  if (isJordanDemoProspect({ name, email, company })) return true;
  const safeSource = String(source || "pilot_discovery");
  if (["demo", "synthetic", "pilot_demo"].includes(safeSource)) return true;
  return Boolean(isSynthetic);
}

/**
 * Separate taxonomy used by commercial acceptance counts.
 * Placeholder / fictional emails never enter verified contactable counts.
 */
export function classifyProspectTaxonomy(row = {}) {
  const email = row.email || "";
  const placeholder = isPlaceholderEmail(email);
  const fictional =
    Boolean(row.is_synthetic) ||
    isJordanDemoProspect({ name: row.name, email, company: row.company });
  const orgVerified =
    !fictional &&
    Boolean(
      row.public_source_verified_at ||
        row.organization_verified ||
        (row.public_source_id && row.public_source_url),
    );
  const businessContactVerified =
    orgVerified && !placeholder && Boolean(row.contact_email_published !== false);
  const outreachConsent = Boolean(row.outreach_consent);
  const qualifiedBuyer =
    businessContactVerified &&
    outreachConsent &&
    ["qualified", "followup_queued"].includes(String(row.lead_state || ""));
  return {
    fictional,
    placeholder_email: placeholder,
    verified_organization: orgVerified,
    verified_business_contact: businessContactVerified,
    qualified_buyer: qualifiedBuyer,
    outreach_consent: outreachConsent,
    contactable: businessContactVerified && !fictional,
  };
}
