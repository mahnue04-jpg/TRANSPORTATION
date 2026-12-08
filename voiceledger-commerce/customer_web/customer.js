"use strict";

const byId = (id) => document.getElementById(id);
const isTest = document.body.dataset.mode !== "live";
const storageKey = isTest ? "voiceledger-checkout-recovery" : "voiceledger-live-checkout-recovery";
const paymentLabel = isTest ? "TEST payment" : "Payment";
const fileSuffix = isTest ? "-TEST" : "";
const report = (message) => { byId("status").textContent = message; };
const api = (path, body) => fetch("/api/voiceledger/customer/" + path, {
    method: "POST",
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
});

function save(blob, filename) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const checkout = byId("checkout");
if (checkout) {
    const bytes = crypto.getRandomValues(new Uint8Array(32));
    byId("new-code").value = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
    checkout.addEventListener("submit", async (event) => {
        event.preventDefault();
        const button = checkout.querySelector("button");
        const fields = Object.fromEntries(new FormData(checkout));
        const recovery_code = byId("new-code").value;
        button.disabled = true;
        report("Opening secure Stripe checkout…");
        try {
            const response = await api("checkout", { ...fields, recovery_code });
            if (response.status === 403 && isTest) {
                report("Check your staging access code and try again.");
                return;
            }
            if (!response.ok) throw new Error("checkout");
            const { url } = await response.json();
            const target = new URL(url);
            if (target.origin !== "https://checkout.stripe.com") throw new Error("checkout");
            try { sessionStorage.setItem(storageKey, recovery_code); } catch { /* A saved code also works. */ }
            location.assign(target.href);
        } catch {
            report(isTest ? "Couldn’t start checkout. Check your TEST email and try again." : "Couldn’t start checkout. Check your purchase email and try again.");
        } finally {
            button.disabled = false;
        }
    });
}

const delivery = byId("delivery");
let currentCode;
let currentLicense;
async function loadPurchase(code, attempts = 1, generation = ++purchaseGeneration) {
    delivery.hidden = true;
    currentCode = undefined;
    currentLicense = undefined;
    if (!/^[0-9a-f]{64}$/.test(code)) {
        report("Enter the 64-character recovery code from checkout.");
        return;
    }
    for (let attempt = 0; attempt < attempts; attempt++) {
        if (generation !== purchaseGeneration) return;
        const response = await api("purchase", { recovery_code: code });
        if (!response.ok) throw new Error("purchase");
        const data = await response.json();
        if (generation !== purchaseGeneration) return;
        if (data.status === "paid") {
            currentCode = code;
            currentLicense = data.license;
            byId("license-type").textContent = (data.license.license_type === "business" ? "Business" : "Personal") + (isTest ? " · TEST" : "");
            byId("version").textContent = data.license.version;
            byId("downloads").textContent = data.downloads_remaining;
            byId("package").disabled = !data.downloads_remaining;
            delivery.hidden = false;
            report(paymentLabel + " verified.");
            return;
        }
        if (data.status === "revoked") {
            report("This purchase no longer has download or license access.");
            return;
        }
        report(paymentLabel + " is awaiting verification. No download has been released.");
        if (attempt + 1 < attempts) await new Promise((resolve) => setTimeout(resolve, 2500));
    }
}

let purchaseGeneration = 0;
function showPurchase(code, attempts) {
    const generation = ++purchaseGeneration;
    loadPurchase(code, attempts, generation).catch(() => {
        if (generation === purchaseGeneration) report("Purchase access is unavailable. Check your recovery code and try again.");
    });
}

if (delivery) {
    byId("package").addEventListener("click", async () => {
        const button = byId("package");
        const code = currentCode;
        const license = currentLicense;
        let generation;
        button.disabled = true;
        try {
            const response = await api("download", { recovery_code: code });
            if (!response.ok) throw new Error("download");
            save(await response.blob(), "VoiceLedger-Pro" + fileSuffix + ".zip");
            if (code !== currentCode) return;
            generation = ++purchaseGeneration;
            await loadPurchase(code, 1, generation);
        } catch {
            if (generation === purchaseGeneration && currentCode === undefined && code) {
                currentCode = code;
                currentLicense = license;
                delivery.hidden = false;
            }
            if (code === currentCode) report("The download is unavailable. Reopen your purchase to check its status.");
        } finally {
            if (code === currentCode) button.disabled = !Number(byId("downloads").textContent);
        }
    });
    byId("license").addEventListener("click", async () => {
        const code = currentCode;
        if (!code || !currentLicense) return;
        try {
            const response = await api("purchase", { recovery_code: code });
            if (!response.ok) throw new Error("license");
            const data = await response.json();
            if (data.status !== "paid") throw new Error("license");
            save(new Blob([JSON.stringify(data.license, null, 2)], { type: "application/json" }), "VoiceLedger-Pro" + fileSuffix + "-license.json");
        } catch {
            report("This license is currently unavailable.");
        }
    });
}

const recovery = byId("recover");
if (recovery) {
    recovery.addEventListener("submit", (event) => {
        event.preventDefault();
        showPurchase(byId("recovery-code").value.trim().toLowerCase(), 1);
    });
}
if (document.body.dataset.view === "complete") {
    history.replaceState(null, "", "/complete");
    let code;
    try { code = sessionStorage.getItem(storageKey); } catch { /* Use the recovery page. */ }
    if (code) showPurchase(code, 20);
    else report("Enter your saved recovery code to check this purchase.");
}
