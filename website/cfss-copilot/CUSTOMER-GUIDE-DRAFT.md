# CFSS Budget Co-Pilot — customer manual

**Product:** CFSS Budget Co-Pilot 1.4.0-rc.1  
**Status:** Fictional-data release candidate. Not for sale. Professional DHS/program review is still pending. No reviewer has signed the professional review packet.  
**Data rule:** Fictional numbers only. This manual does not authorize real participant, payroll, medical, or FMS records.

This file is the customer manual for the offline evaluation package. It is not an approval, a service authorization, or a statement that AMICOR is an FMS provider.

## Install on Windows

These steps were written for the evaluation ZIP. This release candidate was checked on Windows. macOS steps below were not executed on a Mac.

1. Extract the entire ZIP into a private folder. Keep the extracted files together. The app folder contains `index.html`, `app.js`, `planning.js`, and `style.css`.
2. Open PowerShell in that extracted folder (the folder that directly contains `index.html`).
3. Run:

```
python -m http.server 8765 --bind 127.0.0.1
```

4. Open `http://127.0.0.1:8765/` in a current browser. That address is the CFSS app on this computer only.
5. Leave the PowerShell window open while you use the app. Close it when you are finished. Do not remove `--bind 127.0.0.1` and do not expose the server to your network.

If `python` is not recognized, install Python 3 from python.org and try again. Do not upload the folder to a public website.

## Install on macOS

These are the corresponding steps for a Mac. They were not tested on macOS for this release candidate.

1. Extract the entire ZIP into a private folder.
2. Open Terminal in the extracted folder that directly contains `index.html`.
3. Run:

```
python3 -m http.server 8765 --bind 127.0.0.1
```

4. Open `http://127.0.0.1:8765/` in a current browser.
5. Leave Terminal open while you use the app. Do not expose the server beyond this computer.

## Offline use

Calculations run in the browser on this computer. The app does not require an account, an upload, or a network connection to calculate a plan. You can disconnect from the internet after the page has loaded.

External links, including support and public DHS references, open only if you choose them and only if a network is available. Ordinary browser or hosting logs can exist only if you deliberately host the page somewhere else. The local server above is loopback-only.

Refreshing the page clears entries that you did not export.

## Fictional data only

Use invented amounts. Choose **Load fictional example** or type made-up figures. Do not enter participant names, case numbers, Social Security numbers, medical information, real service plans, payroll records, or FMS statements.

The built-in example is an arithmetic illustration: entered budget $48,000, 12 plan months, 3 months elapsed, $9,500 spent, wage $20, 30 hours a week, 17% employer-related costs, $200 other recurring, $450 one-time, and an alternate wage and schedule of $22 and 28 hours. It is not a real authorization.

## What you can do

1. Enter a fictional authorized budget, plan length, months elapsed, and spent-to-date amount.
2. Optionally enter authorization start, authorization end, and an as-of date. Choose **Apply authorization dates to plan months**. The button fills whole calendar months (minimum 1, maximum 12) and whole months elapsed, capped at the plan length. It does nothing while you are still typing. If the end date is before the start, the span is over 12 months, or a date is invalid, the page shows an error and leaves the month fields unchanged. After a successful apply, choose **Calculate scenarios**. The month fields remain the calculation source.
3. After you calculate an applied date range, the outlook shows the start, end, as-of date, and months left, with a note that the forecast uses whole months through the entered end date and is not an official authorization balance.
4. Enter a fictional worker wage, weekly hours, and employer-related cost percentage.
5. Optionally split fictional goods and services, mileage, provider expenses, other recurring amounts, and one-time purchases. The page shows the monthly sum before you apply it. One-time purchases are not part of that monthly sum. Choose **Apply expense split** and confirm. Apply copies the monthly sum into Other recurring expenses and the one-time amount into the one-time field. It replaces those fields; it does not add the same amounts a second time inside the formula. These buckets sit inside the same entered budget. Do not double-count them, and do not treat them as approved purchases.
6. Choose **Calculate scenarios**. If projected spending is over the entered budget, the existing overspending warning remains visible, including when the amounts came from the expense split.
7. Compare an optional second wage and weekly schedule. Expand monthly FMS reconciliation only with fictional individual-month amounts. Leave unknown months blank. Do not type a cumulative year-to-date total as if it were one month.
8. Save a JSON plan, restore it, export CSV, print, or download the planning review report and bilingual summary. Keep files private.

## Backup and restore

- **Save plan (JSON)** downloads a readable planning file. It is not encrypted.
- **Open saved plan (JSON)** restores a supported planning file after you choose it. A file that fails validation does not replace the current entries.
- **Password-protected plan backup** downloads an encrypted copy on this device. It requires a private browser context (localhost or HTTPS). The password must be 12 to 256 characters.
- **Backup reminder:** download an encrypted backup before you close the page if you need to keep the fictional scenario. A forgotten password cannot be recovered. Keep the file and the password separate and private. Refreshing the page clears entries that were not exported.
- Receipt worksheets and extra fictional profiles last for the browser session only. They are not included in plan exports. Refreshing clears them.

## What the app does not do

This is a planning estimate, not DHS or FMS accounting, and not an official authorization balance.

The app does not:

- Decide CFSS eligibility
- Create or change a DHS service authorization
- Approve wages, hours, goods, services, or purchases
- Process payroll or pay a worker
- Replace a consultation services provider, lead agency, case manager, or financial management services (FMS) provider
- Act as an FMS provider. AMICOR is not an FMS provider
- Guarantee that money shown as remaining can be spent
- Check CFSS tiered wage floors, bargaining terms, overtime, or wage laws
- Accept payment. Sales stay disabled for this release candidate

Confirm every real decision with the approved plan and with the consultation services and FMS providers.

## Support

Support and general questions: https://getamicor.com/contact

Do not send participant names, medical information, real budget figures, FMS statements, payroll records, or saved plan files. The support form is separate from this calculator and does not receive what you type here.

Qualitative evaluation comments can also use the in-page evaluation link. The same privacy rule applies.

## Accessibility

Controls can be reached from the keyboard. Fields have visible labels. Buttons and results use text, not color alone, for overspending. The layout is intended to remain usable when you zoom the browser. Focus moves to the budget outlook after **Calculate scenarios**.

Automated checks cover labels, keyboard behavior, and fictional calculation display. They do not by themselves prove full conformance. Screen-reader acceptance on iPhone Safari (VoiceOver) and Android Chrome (TalkBack) is still a manual step and is not claimed as complete for this release candidate.

## Language inventory

<!--
Language inventory
Locales present in the speech language select and in budgetLanguageCopy:
en-US, so-SO, ar-SA, fr-FR, es-ES, pt-BR, zh-CN, de-DE, hi-IN, ja-JP, it-IT, ru-RU, el-GR, ko-KR, tr-TR

Verified by automated tests when the browser accessibility suite is run:
- The speech language list contains those 15 locale values, in that order.
- For each locale, six canned budget topics format the same calculated figures
  (entered budget, remaining entered budget, estimated monthly cost, projected total,
  estimated budget difference, and estimated future costs) and include a translated safety sentence.
- Canned question phrases, including the stored alternate phrasings, route to those same figures.
  Text that does not match a canned question is rejected and does not change budget fields.
- Speech practice and localized playback do not change the entered budget or the calculated variance.
- The English calculate() result is the only calculation. Translations format that result.

Not verified, and therefore experimental:
- On-device speech recognition accuracy
- Natural financial speech, free-form questions, or paraphrases that the canned list does not contain
- A claim that any language is fully supported for natural financial conversation

Do not mark a language fully supported for natural financial speech.
No automated test proves that free-form speech in every locale calculates an equivalent budget.
-->

Locales already in the app, from the speech language list and `budgetLanguageCopy`:

| Locale | Name in the language list |
|---|---|
| en-US | English |
| so-SO | Af-Soomaali |
| ar-SA | العربية |
| fr-FR | Français |
| es-ES | Español |
| pt-BR | Português |
| zh-CN | 中文 |
| de-DE | Deutsch |
| hi-IN | हिन्दी |
| ja-JP | 日本語 |
| it-IT | Italiano |
| ru-RU | Русский |
| el-GR | Ελληνικά |
| ko-KR | 한국어 |
| tr-TR | Türkçe |

**Verified by automated tests, when the browser accessibility suite is run:** the 15 locales above are present; each locale formats the same six calculated budget figures and shows a translated safety sentence; canned questions route to those figures; unrecognized questions are rejected; speech practice does not change budget fields. The English `calculate()` function is the only arithmetic. A translation does not recompute the budget.

**Experimental:** on-device speech recognition, spoken playback, and any natural or free-form financial question that is not one of the canned phrases. No language is fully supported for natural financial speech. No test proves that free-form speech produces an equivalent calculation in every locale.

Existing translation strings are part of the app. This manual does not rewrite them.

## Still pending

Professional program review is still pending. See `PROFESSIONAL-REVIEW-PACKET.md`. The reviewer result is blank on purpose. This manual does not record an approval, a signature, or permission to use real participant data.

Sales, pricing, checkout, and payment collection stay off. Do not treat a passing automated test as DHS approval or as permission to sell this product.
