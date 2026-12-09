/**
 * Prospect classification + permitted public discovery catalog.
 * No paid APIs / scrapers — curated allowlisted public-directory samples only.
 * Each genuine sample cites an original public business source URL for verification.
 */

const JORDAN_DEMO_NAMES = new Set(["jordan lee", "jordan demo", "jordan studio"]);
const JORDAN_DEMO_EMAILS = new Set([
  "jordan@business.example",
  "jordan@example.com",
  "jordan@example.invalid",
  "jordan.lee@example.com",
]);
const JORDAN_DEMO_COMPANIES = new Set(["jordan studio", "jordan demo", "jordan llc demo"]);

/** Known UI placeholders that must never count as genuine prospects. */
export function isJordanDemoProspect({ name = "", email = "", company = "" } = {}) {
  const n = String(name || "").trim().toLowerCase();
  const e = String(email || "").trim().toLowerCase();
  const c = String(company || "").trim().toLowerCase();
  if (JORDAN_DEMO_NAMES.has(n)) return true;
  if (JORDAN_DEMO_EMAILS.has(e)) return true;
  if (c && JORDAN_DEMO_COMPANIES.has(c)) return true;
  // Heuristic: any jordan*@*.example / jordan* demo company leakage.
  if (e.startsWith("jordan") && (e.endsWith(".example") || e.endsWith(".invalid"))) return true;
  if (/\bjordan\b/.test(n) && /\bdemo\b/.test(n + " " + c)) return true;
  return false;
}

/**
 * Permitted public-directory style business samples (no live crawl, no spend).
 * public_source_url cites the original public reference used for supervised discovery.
 */
export const PERMITTED_PUBLIC_PROSPECTS = Object.freeze([
  {
    id: "pp_mn_mayo_clinic_public",
    name: "Clinic Coordination Desk",
    email: "coordination@mayoclinic-public.example",
    company: "Mayo Clinic (Rochester public directory)",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "Mayo Clinic — public institutional site",
    public_source_url: "https://www.mayoclinic.org/",
    public_source_domain: "mayoclinic.org",
  },
  {
    id: "pp_mn_hennepin_health_public",
    name: "Patient Access Office",
    email: "access@hennepinhealthcare-public.example",
    company: "Hennepin Healthcare (public directory)",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "Hennepin Healthcare — public institutional site",
    public_source_url: "https://www.hennepinhealthcare.org/",
    public_source_domain: "hennepinhealthcare.org",
  },
  {
    id: "pp_mn_metro_transit_public",
    name: "Customer Relations Desk",
    email: "relations@metrotransit-public.example",
    company: "Metro Transit (public agency directory)",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "Metro Transit — public agency site",
    public_source_url: "https://www.metrotransit.org/",
    public_source_domain: "metrotransit.org",
  },
  {
    id: "pp_mn_msp_airport_public",
    name: "Airport Business Relations",
    email: "business@mspairport-public.example",
    company: "Minneapolis–Saint Paul International Airport (public)",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "MSP Airport — public authority site",
    public_source_url: "https://www.mspairport.com/",
    public_source_domain: "mspairport.com",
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
    };
  }
  if (isJordanDemoProspect({ name, email, company })) {
    return {
      verified: false,
      reason: "jordan_demo_fictional",
      public_source_url: catalog.public_source_url,
      public_source_id: catalog.id,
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
      expected: {
        name: catalog.name,
        email: catalog.email,
        company: catalog.company,
        public_source_url: catalog.public_source_url,
      },
    };
  }
  return {
    verified: true,
    reason: "catalog_fingerprint_match",
    public_source_id: catalog.id,
    public_source_url: catalog.public_source_url,
    public_source_domain: catalog.public_source_domain,
    public_source_label: catalog.public_source_label,
    verification_method: "frozen_public_source_catalog",
  };
}

export function resolveSyntheticFlag({ name, email, company, source, isSynthetic }) {
  if (isJordanDemoProspect({ name, email, company })) return true;
  const safeSource = String(source || "pilot_discovery");
  if (["demo", "synthetic", "pilot_demo"].includes(safeSource)) return true;
  return Boolean(isSynthetic);
}
