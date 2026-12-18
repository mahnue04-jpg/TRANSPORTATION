# AMICOR Tax AI Foundation

**Date:** 2026-12-18  
**Branch purpose:** Independent Tax AI foundation. No production merge, deploy, filing, or certification.  
**Package:** `backend/app/core/tax_ai/`  
**API:** owner-gated `/api/nova/tax-ai`  
**Data:** synthetic fixtures only

This document records inventory, official research, filing-path comparison, calculator scope, privacy requirements, and remaining blockers. It does **not** claim IRS certification, Minnesota certification, filing readiness, or that AMICOR is an authorized e-file provider. No tax return was transmitted.

Nova Core V1 freeze (`docs/AMICOR_NOVA_CORE_V1_PRODUCTION_FREEZE.md`) prohibits adding tax into frozen Nova Core surfaces. Tax AI is a new independent package. Frozen Workspace, Communications, Government, Business, Nova router/service, Delivery, and Freight were not modified for tax features.

## 1. VoiceLedger inventory

VoiceLedger Pro hosted product source is **not in this repository**. Inventory used:

- public AMICOR pages in this repo
- `backend/app/core/nova/commercial_products.py`
- read-only public staging preview: https://voiceledger-pro-staging-v15.onrender.com/

### Present

- VoiceLedger Pro is described as a browser-local income, expense, and mileage ledger.
- Public store copy: financial entries stay in the browser on the customer's device, not AMICOR servers.
- Product page: live sales disabled; version 1.7.0-rc.1; records stay in the browser until export.
- Staging preview (read-only, 2026-12-18): "Saved ledger stays on this device"; no bank connection; live sale and license activation remain disabled.
- Staging includes a simplified tax-reserve worksheet labeled a planning estimate, not a tax return, and CSV exports labeled accountant-reviewable records, not completed IRS forms.
- Staging notice: not an IRS filing service or a substitute for a qualified tax preparer.
- Central Intelligence ingests VoiceLedger events only when `NOVA_NCI_REPORT_PATH` is set.

### Absent

- VoiceLedger hosted application source in this repo
- tax engine
- e-file / MeF transmitter
- IRS or Minnesota software certification
- server-side taxpayer store
- server-side SSN / ITIN / EIN collection
- Form 1040 or Minnesota M1 generation
- bank connection and automatic cross-device sync

Honesty statement: VoiceLedger can help a customer keep local records and planning estimates. It does not prepare or file tax returns.

## 2. Official IRS findings

Citations were fetched on 2026-12-18. No IRS e-file application was submitted.

### Publication 3112 (Rev. 11-2026)

https://www.irs.gov/pub/irs-pdf/p3112.pdf

- Authorized IRS e-file Provider roles include Electronic Return Originator (ERO), Intermediate Service Provider, Transmitter, Software Developer, and Online Provider.
- A Software Developer develops software for formatting electronic return information according to IRS e-file specifications and/or transmitting electronic return information directly to the IRS. Software Developers must pass acceptance or assurance testing.
- A Transmitter sends electronic return data directly to the IRS.
- EROs may transmit themselves or contract with an accepted third-party transmitter.
- Online Provider is a secondary role and must be combined with another provider option.

### Publication 4163 (Rev. 12-2025), Processing Year 2026

https://www.irs.gov/pub/irs-pdf/p4163.pdf

- Software Developers must pass ATS.
- If software development is the only IRS e-file role, principals and responsible officials need not pass a suitability check. If the Software Developer also performs other provider functions, suitability applies.

### Publication 4164 (Rev. 12-2025), Processing Year 2026

https://www.irs.gov/pub/irs-pdf/p4164.pdf

- MeF Guide for Software Developers and Transmitters for Processing Year 2026.

### Publication 1436 (Rev. 10-2026), Tax Year 2026

https://www.irs.gov/pub/irs-pdf/p1436.pdf

- Software Developer ETIN stays in Test and is not moved to Production.
- Software Identification Number is assigned per product; a new Software Identification Number is needed for each tax year and each tax package.
- A2A users must register systems to obtain a System ID.
- ATS opened October 13, 2026.

### Publication 5078 (Rev. 12-2025), Processing Year 2026

https://www.irs.gov/pub/irs-pdf/p5078.pdf

- Each Software Developer must pass testing for each form type and tax year supported.
- If a Software Developer intends to transmit production submissions, they must register as both Software Developer and Transmitter.

Index: https://www.irs.gov/e-file-providers/modernized-e-file-mef-user-guides-and-publications

## 3. Official Minnesota findings

### Software Providers page, updated July 15, 2026

https://www.revenue.state.mn.us/software-providers

- Minnesota must certify software used to prepare Minnesota tax forms and schedules before transmitting electronic or substitute forms.
- Tax year 2026 Letter of Intent had to be submitted no later than October 30, 2026. Late submissions are not accepted.
- Today is December 18, 2026, so the TY2026 LOI window has closed. The next cycle is a regulatory dependency.
- After LOI approval: substitute forms approval; e-file ATS scenarios on SES; fraud leads and reporting standards.

### Electronic Scenario Requirements

https://www.revenue.state.mn.us/electronic-scenario-requirements

- Minnesota does not allow software products to register for electronic filing only. Electronic filing products must also pass substitute forms testing.

### 2026 LOI language

https://www.revenue.state.mn.us/sites/default/files/2026-07/2026-loi-final.pdf

- Providers must obtain an ETIN by becoming an IRS Authorized e-File Provider.
- An LOI is required for each product.
- This foundation did **not** submit an LOI or any e-file application.

## 4. Filing-path comparison

| Path | Transmit in this phase? | Notes |
| --- | --- | --- |
| AMICOR as Software Developer only | No | Later path if owners authorize. Software Developer ETIN stays in Test. Production send still needs a Transmitter. |
| AMICOR as Transmitter | No | Requires Transmitter registration, communications testing, suitability, and production operations. Not authorized now. |
| Partner with authorized transmitter or ERO | No | Pub 3112 allows EROs to contract with a third-party transmitter. Partner fees and outreach are not authorized now. |

**Recommendation:** Do not transmit returns in this foundation phase. Do not register AMICOR as a Transmitter now. If owners later authorize tax-software work, start as Software Developer research only and keep live filing with an already-authorized transmitter or ERO until IRS/Minnesota requirements, ATS, and owner approvals are complete. AMICOR is not an authorized e-file provider today.

## 5. Calculator architecture

Implemented in `backend/app/core/tax_ai/`:

- pure functions
- integer cents
- no LLM math
- versioned tax-year tables
- explicit `UnsupportedFormError` for unimplemented forms and statuses
- explicit `UnverifiedTableError` / `unverified_table` blocker when a table is not officially verified

Verified 2026 figures used:

- Single standard deduction **$16,100** — IRS Rev. Proc. 2025-32 §4.14(1), IRB 2025-45, and IRS Working Families Tax Cuts page.
- Unmarried-individual Tax Rate Schedule — Rev. Proc. 2025-32 Table 3.

The calculator produces a **simplified synthetic** rate-schedule result for fixtures. It is not Form 1040, not the IRS Tax Table, not Minnesota tax, and not filing-ready.

Supported fixture path: `foundation_1040_single_standard_deduction` for tax year 2026, filing status single, standard deduction, not itemizing, not aged/blind, not a dependent.

## 6. Synthetic fixtures

`backend/app/core/tax_ai/fixtures/synthetic_taxpayers.json`

- `SYN-TAXPAYER-001` / SSN `000-00-0001`
- `SYN-TAXPAYER-002` / SSN `000-00-0002`
- `SYN-TAXPAYER-003` / SSN `000-00-0003`

Validators refuse real-looking SSN, ITIN, and EIN collection.

## 7. Security and privacy

See `backend/app/core/tax_ai/privacy.py`.

- Isolation from frozen Nova Core / Delivery / Freight / Health stores
- Encryption at rest recommended before any future real taxpayer store
- No logging of TINs
- Written retention required before any real return collection
- Owner-gated access
- No training on taxpayer data
- Transmission refused

## 8. Remaining blockers

- AMICOR is not an IRS Authorized e-file Provider
- No ETIN, EFIN, Software Identification Number, or ATS pass
- Minnesota TY2026 LOI window closed October 30, 2026
- Minnesota certification, substitute forms, SES ATS, and fraud-leads reporting are not started
- No transmitter, communications test, or partner contract
- Calculator does not implement Form 1040, credits, QBI, self-employment tax, Minnesota M1, or Tax Table rounding
- No real taxpayer store, encryption program, or retention schedule for live data
- Additional spend remains unauthorized
