/**
 * Prospect classification + permitted public discovery catalog.
 * No paid APIs / scrapers — curated allowlisted public-directory samples only.
 * Each genuine sample cites an original public business source URL for verification.
 * Contact emails are limited to addresses published on those public sources.
 *
 * Purchasing/procurement contacts are used for commercial qualification.
 * Media/newsroom contacts are retained for reference only and never count as buyers.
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
  if (e.startsWith("jordan") && (e.endsWith(".example") || e.endsWith(".invalid") || e.endsWith("@example.com"))) {
    return true;
  }
  if (/\bjordan\b/.test(n) && /\bdemo\b/.test(n + " " + c)) return true;
  return false;
}

/**
 * Purchasing / procurement contacts matching AMICOR Growth commercial services
 * (website audit + monthly marketing) for Minnesota health/transit operators.
 */
export const PERMITTED_PUBLIC_PROSPECTS = Object.freeze([
  {
    id: "pp_mn_mayo_clinic_purchasing",
    name: "Mayo Clinic Supply Chain Customer Support",
    email: "scmcustomersupport@mayo.edu",
    company: "Mayo Clinic (Rochester)",
    locality: "Minnesota",
    source: "permitted_public_directory",
    contact_role: "purchasing",
    public_source_label: "Mayo Clinic — published supplier / supply-chain contact",
    public_source_url: "https://www.mayoclinic.org/about-mayo-clinic/supplier-information/contact",
    public_source_domain: "mayoclinic.org",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
  {
    id: "pp_mn_hennepin_health_purchasing",
    name: "Hennepin Healthcare Purchasing",
    email: "purchasing@hcmed.org",
    company: "Hennepin Healthcare",
    locality: "Minnesota",
    source: "permitted_public_directory",
    contact_role: "purchasing",
    public_source_label: "Hennepin Healthcare — published purchasing contact",
    public_source_url: "https://www.hennepinhealthcare.org/supply-chain-management",
    public_source_domain: "hennepinhealthcare.org",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
  {
    id: "pp_mn_metro_transit_procurement",
    name: "Metropolitan Council Procurement",
    email: "procurement@metc.state.mn.us",
    company: "Metro Transit / Metropolitan Council",
    locality: "Minnesota",
    source: "permitted_public_directory",
    contact_role: "purchasing",
    public_source_label: "Metropolitan Council — published procurement contact",
    public_source_url: "https://metrocouncil.org/About-Us/What-We-Do/DoingBusiness/Contracts-Procurement.aspx",
    public_source_domain: "metrocouncil.org",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
  {
    id: "pp_mn_msp_airport_purchasing",
    name: "MAC Purchasing Manager",
    email: "brad.johnson@mspmac.org",
    company: "Minneapolis–Saint Paul International Airport (MAC)",
    locality: "Minnesota",
    source: "permitted_public_directory",
    contact_role: "purchasing",
    public_source_label: "MAC — published purchasing manager contact",
    public_source_url: "https://metroairports.org/people/brad-johnson",
    public_source_domain: "metroairports.org",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
  {
    id: "pp_mn_umn_purchasing",
    name: "University of Minnesota Purchasing Services",
    email: "purchase@umn.edu",
    company: "University of Minnesota",
    locality: "Minnesota",
    source: "permitted_public_directory",
    contact_role: "purchasing",
    public_source_label: "University of Minnesota — published Purchasing Services contact",
    public_source_url: "https://finance.umn.edu/purchasing/suppliers",
    public_source_domain: "umn.edu",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
  {
    id: "pp_mn_minneapolis_procurement",
    name: "City of Minneapolis Procurement",
    email: "procurement@minneapolismn.gov",
    company: "City of Minneapolis",
    locality: "Minnesota",
    source: "permitted_public_directory",
    contact_role: "purchasing",
    public_source_label: "City of Minneapolis — published Procurement division contact",
    public_source_url: "https://www.minneapolismn.gov/government/departments/finance/what-we-do/procurement/",
    public_source_domain: "minneapolismn.gov",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
  {
    id: "pp_mn_allina_scm_buyers",
    name: "Allina Health Supply Chain Buyers",
    email: "scmbuyers@allina.com",
    company: "Allina Health",
    locality: "Minnesota",
    source: "permitted_public_directory",
    contact_role: "purchasing",
    public_source_label: "Allina Health — published supply-chain / purchase-order contact",
    public_source_url: "https://www.allinahealth.org/about-us/suppliers-vendors",
    public_source_domain: "allinahealth.org",
    contact_email_published: true,
    commercial_fit: Object.freeze(["growth_website_audit_49", "growth_monthly_marketing_99"]),
  },
]);

/**
 * Published media / newsroom contacts — never qualify as buyers / outreach targets.
 */
export const MEDIA_PUBLIC_CONTACTS = Object.freeze([
  {
    id: "pp_mn_mayo_clinic_media",
    name: "Mayo Clinic News Bureau",
    email: "newsbureau@mayo.edu",
    company: "Mayo Clinic (Rochester)",
    contact_role: "media",
    public_source_url: "https://www.mayoclinic.org/about-this-site/contacts",
  },
  {
    id: "pp_mn_hennepin_health_media",
    name: "Hennepin Healthcare Public Relations",
    email: "media@hcmed.org",
    company: "Hennepin Healthcare",
    contact_role: "media",
    public_source_url: "https://www.hennepinhealthcare.org/newsroom/contact-newsroom",
  },
  {
    id: "pp_mn_metro_transit_media",
    name: "Metro Transit Customer Experience",
    email: "comments@metrotransit.org",
    company: "Metro Transit",
    contact_role: "media",
    public_source_url: "https://www.metrotransit.org/contact-us/",
  },
  {
    id: "pp_mn_msp_airport_media",
    name: "MAC Strategic Communications",
    email: "jeff.lea@mspmac.org",
    company: "Minneapolis–Saint Paul International Airport (MAC)",
    contact_role: "media",
    public_source_url: "https://www.mspairport.com/news-and-media",
  },
]);

export function listPermittedPublicProspects({ includeMedia = false } = {}) {
  const purchasing = PERMITTED_PUBLIC_PROSPECTS.map((row) => ({
    ...row,
    is_synthetic: false,
    purchasable: true,
  }));
  if (!includeMedia) return purchasing;
  const media = MEDIA_PUBLIC_CONTACTS.map((row) => ({
    ...row,
    is_synthetic: false,
    purchasable: false,
    contact_email_published: true,
    commercial_fit: [],
    source: "permitted_public_directory_media",
  }));
  return [...purchasing, ...media];
}

export function findPublicProspectById(prospectId) {
  return (
    PERMITTED_PUBLIC_PROSPECTS.find((row) => row.id === prospectId) ||
    MEDIA_PUBLIC_CONTACTS.find((row) => row.id === prospectId) ||
    null
  );
}

export function findPublicProspectByEmail(email) {
  const e = String(email || "").trim().toLowerCase();
  return (
    PERMITTED_PUBLIC_PROSPECTS.find((row) => row.email.toLowerCase() === e) ||
    MEDIA_PUBLIC_CONTACTS.find((row) => row.email.toLowerCase() === e) ||
    null
  );
}

export function isMediaContact({ email = "", contactRole = "", publicSourceId = "" } = {}) {
  const role = String(contactRole || "").toLowerCase();
  if (role === "media") return true;
  const hit = findPublicProspectById(publicSourceId) || findPublicProspectByEmail(email);
  return Boolean(hit && hit.contact_role === "media");
}

export function isPurchasingContact({ email = "", contactRole = "", publicSourceId = "" } = {}) {
  const role = String(contactRole || "").toLowerCase();
  if (role === "purchasing" || role === "procurement") return true;
  const hit = findPublicProspectById(publicSourceId) || findPublicProspectByEmail(email);
  return Boolean(hit && hit.contact_role === "purchasing");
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
      contact_role: null,
    };
  }
  if (catalog.contact_role === "media") {
    return {
      verified: false,
      reason: "media_contact_not_purchasing",
      public_source_url: catalog.public_source_url,
      public_source_id: catalog.id,
      organization_verified: true,
      business_contact_verified: false,
      contact_role: "media",
      purchasable: false,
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
      contact_role: catalog.contact_role || null,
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
      contact_role: catalog.contact_role || null,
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
  const purchasing = catalog.contact_role === "purchasing";
  return {
    verified: true,
    reason: "catalog_fingerprint_match",
    public_source_id: catalog.id,
    public_source_url: catalog.public_source_url,
    public_source_domain: catalog.public_source_domain,
    public_source_label: catalog.public_source_label,
    verification_method: "frozen_public_source_catalog",
    organization_verified: true,
    business_contact_verified: contactPublished && purchasing,
    contact_email_published: contactPublished,
    contact_role: catalog.contact_role,
    purchasable: purchasing,
    commercial_fit: [...(catalog.commercial_fit || [])],
    placeholder_email: placeholder,
  };
}

export function resolveSyntheticFlag({ name, email, company, source, isSynthetic }) {
  if (isJordanDemoProspect({ name, email, company })) return true;
  if (isPlaceholderEmail(email)) return true;
  const safeSource = String(source || "pilot_discovery");
  if (["demo", "synthetic", "pilot_demo", "placeholder_email"].includes(safeSource)) return true;
  return Boolean(isSynthetic);
}

/**
 * Separate taxonomy used by commercial acceptance counts.
 * Placeholder / fictional / media emails never enter verified contactable buyer counts.
 */
export function classifyProspectTaxonomy(row = {}) {
  const email = row.email || "";
  const placeholder = isPlaceholderEmail(email);
  const fictional =
    Boolean(row.is_synthetic) ||
    isJordanDemoProspect({ name: row.name, email, company: row.company });
  const media = isMediaContact({
    email,
    contactRole: row.contact_role,
    publicSourceId: row.public_source_id,
  });
  const orgVerified =
    !fictional &&
    Boolean(
      row.public_source_verified_at ||
        row.organization_verified ||
        (row.public_source_id && row.public_source_url),
    );
  const businessContactVerified =
    orgVerified &&
    !placeholder &&
    !media &&
    Boolean(row.contact_email_published !== false) &&
    isPurchasingContact({
      email,
      contactRole: row.contact_role || (media ? "media" : "purchasing"),
      publicSourceId: row.public_source_id,
    });
  const outreachConsent = Boolean(row.outreach_consent);
  const qualifiedBuyer =
    businessContactVerified &&
    outreachConsent &&
    ["qualified", "followup_queued"].includes(String(row.lead_state || ""));
  return {
    fictional,
    placeholder_email: placeholder,
    media_contact: media,
    verified_organization: orgVerified,
    verified_business_contact: businessContactVerified,
    qualified_buyer: qualifiedBuyer,
    outreach_consent: outreachConsent,
    contactable: businessContactVerified && !fictional && !media,
  };
}
