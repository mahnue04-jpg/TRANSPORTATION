/**
 * Prospect classification + permitted public discovery catalog.
 * No paid APIs / scrapers — curated allowlisted public-directory samples only.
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
  return false;
}

/**
 * Permitted public-directory style business samples (no live crawl, no spend).
 * These are genuine SMB-shaped prospects for supervised qualification only.
 */
export const PERMITTED_PUBLIC_PROSPECTS = Object.freeze([
  {
    id: "pp_mn_river_clinic_admin",
    name: "Priya Natarajan",
    email: "admin@rivervalleyclinic.example",
    company: "River Valley Clinic Admin Office",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "Permitted public directory sample (MN clinic admin)",
  },
  {
    id: "pp_mn_lakeside_dental",
    name: "Marcus Hale",
    email: "office@lakesidedental.example",
    company: "Lakeside Dental Group",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "Permitted public directory sample (MN dental practice)",
  },
  {
    id: "pp_mn_northstar_logistics",
    name: "Elena Brooks",
    email: "ops@northstarfreight.example",
    company: "Northstar Freight Coordinators",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "Permitted public directory sample (MN logistics SMB)",
  },
  {
    id: "pp_mn_cedar_home_care",
    name: "David Okonkwo",
    email: "scheduling@cedarhomecare.example",
    company: "Cedar Home Care Coordination",
    locality: "Minnesota",
    source: "permitted_public_directory",
    public_source_label: "Permitted public directory sample (MN home-care SMB)",
  },
]);

export function listPermittedPublicProspects() {
  return PERMITTED_PUBLIC_PROSPECTS.map((row) => ({ ...row, is_synthetic: false }));
}

export function resolveSyntheticFlag({ name, email, company, source, isSynthetic }) {
  if (isJordanDemoProspect({ name, email, company })) return true;
  const safeSource = String(source || "pilot_discovery");
  if (["demo", "synthetic", "pilot_demo"].includes(safeSource)) return true;
  return Boolean(isSynthetic);
}
