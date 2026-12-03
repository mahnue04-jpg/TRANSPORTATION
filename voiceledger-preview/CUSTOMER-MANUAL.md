# VoiceLedger Pro customer manual

VoiceLedger Pro v1.6. Release candidate 1.7.0 (`1.7.0-rc.1`).

This is an evaluation release candidate. Live sale, license activation, and Minnesota sales-tax collection are not enabled. There is no license key to enter. Support is at https://getamicor.com/contact.

VoiceLedger keeps a local record of income, expenses, mileage, and invoices. It is a recordkeeping aid. It is not tax advice, a tax return, a bank balance, or an accounting statement.

## Install

The evaluation archive is a ZIP file. Extract the entire archive to a private folder on your computer. Serve that extracted folder on this machine. Do not rely on opening the HTML file directly if you want consistent browser storage.

Windows and macOS:

1. Extract the ZIP.
2. Open a terminal in the extracted `VoiceLedger-Evaluation` folder.
3. Run:

```
python -m http.server 8765 --bind 127.0.0.1
```

4. Open http://127.0.0.1:8765/ in your browser.

Use the same browser profile, the same address, and the same port each time. A different browser, a private window, or a different port is a different storage location. This manual was written for that local setup. The release checks in this package were run on Windows. macOS steps are the same commands and were not executed on a Mac for this release candidate.

## What stays on this computer

Records are stored in this browser's local storage. VoiceLedger does not connect to a bank. It does not upload the ledger unless you export a file yourself and then move that file. Speech recognition, when the browser provides it, may send audio to the browser's speech service. Do not speak card numbers or other secrets.

There is no cloud sync. Clearing the browser's site data deletes the ledger unless you have a backup file.

## Explicit save

Speaking, pausing, or typing a transcript does not write the ledger. Review the words, then save explicitly.

English financial parsing is verified for supported phrases such as "income 250 from Acme for delivery". After review, use Save reviewed entry.

For every language, Done Speaking also opens a confirmation worksheet. The worksheet repeats the transcript. You must type a positive decimal amount and choose income or expense, then confirm, before that worksheet can save. Empty, zero, and non-numeric amounts are rejected. An empty transcript does not create a transaction. If the same date, amount, and type already exist, VoiceLedger warns you before saving.

## Languages

The speech catalog lists 15 languages: English, Af-Soomaali, Arabic, French, Spanish, Portuguese, Chinese, German, Hindi, Japanese, Italian, Russian, Greek, Korean, and Turkish.

English is the only language whose financial parsing is verified. The other catalog languages are not fully supported speech accounting. VoiceLedger does not turn those transcripts into amounts automatically. Use the confirmation worksheet and type the amount yourself. Playback of a transcript needs a local voice for that language. If none is installed, VoiceLedger does not substitute English.

## Backup and restore

Use Tax & Exports to download an ordinary JSON backup or a password-protected encrypted backup. The encrypted file format is `voiceledger-encrypted-v1`. The password is not stored in the file. A wrong password or a damaged file does not replace the ledger.

If this browser has at least one real (non-demo) transaction and there is no backup stamp from the last 7 days, VoiceLedger shows a backup reminder. A successful JSON backup or encrypted backup records that stamp on this browser. The stamp is not a copy of your records. Keep the backup file somewhere private.

Restore replaces the active profile after you confirm. Back up each business profile separately.

## Optional app password

The app password is off by default. In Settings & Help you can set, change, or clear it. VoiceLedger stores only a PBKDF2-SHA256 hash and salt under the local storage key `voiceledger-pro-lock-v1`. It does not store the password.

When a password is set, the next browser session shows an unlock form and hides financial pages until the correct password is entered. A wrong password does not reveal the pages and does not delete the ledger. Clearing the password requires the current password.

This lock does not encrypt the ledger. With no password set, the ledger remains plaintext JSON in `voiceledger-pro-local-v1`, as in earlier versions. A forgotten password cannot be recovered by VoiceLedger. Choose a password you can keep, and keep a backup file.

## Profiles

The original ledger is the Main business profile, and its purpose is business. When you create another profile, choose Business or Personal. Personal profiles show a note that mileage and tax-reserve figures are personal planning estimates, not business deductions. Switching profiles asks you to confirm. Profile ids stay `main` or 32 hexadecimal characters.

## Sample evaluation data

Settings includes Load sample evaluation data. It asks you to confirm. It does not load by itself. The added income, expense, and mileage records are marked demo. Demo records are excluded from totals, the customer period report, accountant exports, and the real transaction counts those views use. You can remove demo rows with Clear Demo Data / Start Fresh. Real rows stay.

## Customer period report

Tax & Exports has a customer period report with Daily, Weekly, Monthly, and Yearly. Daily is today. Weekly is the current Monday through Sunday. Monthly is the current month. Yearly is the selected report year, or the current calendar year when All years is selected. Figures are income, expenses, and net for non-demo transactions in that window and reporting year. Print period report uses a separate print sheet. This report does not change the accountant review report wording.

## Accessibility

Controls added for this release candidate have visible labels and button names, not placeholder-only labels. The app is checked against WCAG 2.0 A and AA and WCAG 2.1 A and AA rules at widths of 320, 390, 768, and 1280 pixels, including no horizontal overflow. Keyboard focus styles match the existing screens. The first-run guidance is a card on the voice page, not a dialog. You can dismiss it. Dismissing it only remembers that choice. It does not delete records.

## Privacy

Data stays in the browser unless you export it. Exports and backups can contain customer names and amounts. Store them privately. Do not post them in public chat or shared notes.

## Limits

- No bank connection, payment processing, or automatic cloud backup.
- No live checkout, license activation, or Minnesota sales-tax collection in this release candidate.
- Not a tax filing service. Mileage rates and the tax-reserve percentage are planning estimates.
- Browser speech may be unavailable, may require HTTPS, and may use an external speech service.
- The service worker registers only on HTTPS. This localhost setup does not guarantee an installed app.
- Other catalog languages are not fully supported speech accounting.
- The optional app password hides screens. It does not encrypt the saved ledger.
