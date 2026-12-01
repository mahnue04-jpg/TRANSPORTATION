# CFSS Budget Co-Pilot — customer guide and acceptance record
Status: internal fictional-data evaluation; proposed customer documentation, not approved for sale or actual participant data.

## Getting started
Extract the entire evaluation ZIP into a private folder. Open index.html in a supported browser. If local-file restrictions prevent operation, serve the extracted folder on loopback only (for example, python -m http.server 8765 --bind 127.0.0.1) and open http://127.0.0.1:8765/. Do not expose this server to a network. No account is required.

## Evaluate the calculator
1. Load fictional example. Expect an entered budget of $48,000, $9,500 spent, estimated future spending of $29,628 and projected difference of $8,872.
2. Review the forecast assumptions and optional alternative staffing scenario. The forecast does not authorize hours, purchases or payroll.
3. Expand monthly FMS reconciliation. Enter individual fictional monthly amounts, not cumulative totals. Leave missing reports blank.
4. Save a fictional plan as JSON, reset, restore the saved plan, export CSV and print. Keep files private. Refreshing the page discards unsaved entries.
5. Change spent-to-date to $51,000 and recalculate. Confirm the negative budget difference and explanatory warning. Restore the fictional example afterward.

## Manual accessibility acceptance — pending
Record build SHA, date, device, OS, browser, tester role and results (pass/fail/not tested). Use fictional data only.
- iPhone Safari with VoiceOver: headings, fields and required labels announced; disclosure expands; results and errors announced; save/restore controls usable.
- Android Chrome with TalkBack: repeat the same sequence.
- Desktop keyboard only: visible focus, logical order, Enter/Space activation, no keyboard traps, focus moves to results.
- Browser zoom 200% and narrow portrait: no clipping, horizontal overflow or lost controls; warnings legible without color alone.
- Actual device JSON/CSV download, restore and print: successful or documented browser limitation.
Record reproducible steps and severity for failures. Do not claim full WCAG conformance from automated screening alone.

## Support and limitations
Use the separate AMICOR general inquiry link for usability feedback. Never attach actual FMS statements, participant details or saved plans. No official DHS/FMS integration, eligibility, authorization, payroll, guaranteed available funds or purchase approval. Consult the approved plan, FMS and consultation services provider before financial decisions. Commercial support, pricing, license, refunds and updates remain unapproved.

## Independent review and release gates
Use PROFESSIONAL-REVIEW-PACKET.md. A qualified independent reviewer must document role, date, scope, changes and acceptance. Resolve blocking findings; record manual accessibility evidence and owner approval of final product terms, privacy and payment/fulfillment. Keep fictional-data restrictions until separately authorized. No sale or actual participant data use is authorized by this guide.
