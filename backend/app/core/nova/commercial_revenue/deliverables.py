"""Deterministic commercial deliverable builders.

These builders inspect supplied or fetched public evidence. They do not
fabricate traffic, rankings, market statistics, or customer results.
"""

from __future__ import annotations

import csv
import io
import ipaddress
import socket
from typing import Any
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

MAX_HTML_BYTES = 200_000
MAX_CSV_BYTES = 200_000
FETCH_TIMEOUT_SECONDS = 8


class DeliverableError(Exception):
    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.message = message
        self.code = code


def _https_url(url: str) -> str:
    cleaned = str(url or "").strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme != "https" or not parsed.hostname:
        raise DeliverableError("A public https URL is required.", code="url_required")
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise DeliverableError("Local addresses cannot be assessed.", code="url_forbidden")
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise DeliverableError("The assessment URL could not be resolved.", code="url_unresolved") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
            raise DeliverableError("Private network addresses cannot be assessed.", code="url_forbidden")
    return cleaned


def fetch_public_html(url: str) -> str:
    target = _https_url(url)
    request = Request(target, headers={"User-Agent": "AMICOR-Operations-Assessment/1.0"})
    try:
        with urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:  # noqa: S310 - public https only after SSRF checks
            raw = response.read(MAX_HTML_BYTES + 1)
    except Exception as exc:
        raise DeliverableError("The public website could not be fetched.", code="fetch_failed") from exc
    if len(raw) > MAX_HTML_BYTES:
        raise DeliverableError("Fetched HTML exceeds the inspection size limit.", code="html_too_large")
    return raw.decode("utf-8", errors="replace")


def build_website_assessment(inputs: dict[str, Any]) -> dict[str, Any]:
    from app.core.nova.moneymaker.qualification import inspect_supplied_html

    url = str(inputs.get("url") or "").strip()
    if not url.startswith("https://"):
        raise DeliverableError("Website assessment requires an https URL.", code="url_required")
    html = str(inputs.get("html") or "")
    fetched = False
    if html:
        if len(html) > MAX_HTML_BYTES:
            raise DeliverableError("Supplied HTML exceeds the inspection size limit.", code="html_too_large")
        inspection = inspect_supplied_html(url, html)
        source = "supplied_html"
    elif inputs.get("fetch_public_page"):
        html = fetch_public_html(url)
        inspection = inspect_supplied_html(url, html)
        fetched = True
        source = "fetched_public_html"
    else:
        findings = [str(item) for item in (inputs.get("findings") or []) if str(item).strip()]
        if not findings:
            raise DeliverableError(
                "Website assessment requires supplied HTML, a public fetch, or observed findings.",
                code="html_or_findings_required",
            )
        inspection = {
            "url": url,
            "findings": findings,
            "links_for_review": [],
            "broken_links_verified": False,
            "performance_measured": False,
            "scope": "Owner-supplied observed findings; not a full accessibility or SEO audit",
            "crawled": False,
            "customer_site_changed": False,
        }
        source = "owner_supplied_findings"
    findings = list(inspection.get("findings") or [])
    recommended = [f"Review and correct: {item}" for item in findings]
    return {
        "kind": "website_assessment",
        "url": url,
        "findings": findings,
        "recommended_next_steps": recommended,
        "inspection": inspection,
        "source": source,
        "fetched": fetched,
        "crawled": False,
        "fabricated_rankings": False,
        "summary": f"{len(findings)} observed findings for {url}",
    }


def _rows_from_inputs(inputs: dict[str, Any]) -> list[dict[str, Any]]:
    rows = inputs.get("rows")
    if isinstance(rows, list) and rows:
        normalized: list[dict[str, Any]] = []
        for row in rows:
            if isinstance(row, dict):
                normalized.append({str(key): row[key] for key in row})
            else:
                normalized.append({"value": row})
        return normalized
    csv_text = str(inputs.get("csv_text") or "")
    if csv_text:
        if len(csv_text.encode("utf-8")) > MAX_CSV_BYTES:
            raise DeliverableError("Spreadsheet input exceeds the size limit.", code="csv_too_large")
        reader = csv.DictReader(io.StringIO(csv_text))
        return [dict(row) for row in reader]
    raise DeliverableError("Spreadsheet reconciliation requires rows or CSV text.", code="rows_required")


def build_spreadsheet_reconciliation(inputs: dict[str, Any]) -> dict[str, Any]:
    rows = _rows_from_inputs(inputs)
    key_field = str(inputs.get("key_field") or "").strip()
    if not key_field:
        key_field = next(iter(rows[0].keys()), "value")
    seen: dict[str, int] = {}
    duplicate_keys: list[str] = []
    missing_values: list[str] = []
    columns = sorted({column for row in rows for column in row})
    for index, row in enumerate(rows, start=1):
        key = str(row.get(key_field, "")).strip()
        if not key:
            missing_values.append(f"row {index}: missing {key_field}")
        else:
            seen[key] = seen.get(key, 0) + 1
            if seen[key] == 2:
                duplicate_keys.append(key)
        for column in columns:
            value = row.get(column)
            if value is None or str(value).strip() == "":
                missing_values.append(f"row {index}: missing {column}")
    change_log = []
    if duplicate_keys:
        change_log.append(f"Identified {len(duplicate_keys)} duplicate keys")
    if missing_values:
        change_log.append(f"Identified {len(missing_values)} missing values")
    if not change_log:
        change_log.append("No duplicates or missing values found")
    return {
        "kind": "spreadsheet_reconciliation",
        "row_count": len(rows),
        "columns": columns,
        "key_field": key_field,
        "duplicate_keys": duplicate_keys,
        "missing_values": missing_values,
        "change_log": change_log,
        "cleaned_row_count": len(rows) - len(duplicate_keys),
        "unsupported_financial_conclusions": False,
    }


def build_workflow_assessment(inputs: dict[str, Any]) -> dict[str, Any]:
    steps = [str(step).strip() for step in (inputs.get("steps") or []) if str(step).strip()]
    if not steps:
        raise DeliverableError("Workflow assessment requires process steps.", code="steps_required")
    supplied_gaps = [str(gap).strip() for gap in (inputs.get("gaps") or []) if str(gap).strip()]
    detected: list[str] = []
    lowered = [step.lower() for step in steps]
    if not any("owner" in step or "approv" in step for step in lowered):
        detected.append("No owner approval step is described")
    if not any("accept" in step for step in lowered):
        detected.append("No customer acceptance step is described")
    if len(steps) != len(set(lowered)):
        detected.append("Duplicate process steps are present")
    if len(steps) < 2:
        detected.append("Workflow has fewer than two steps")
    gaps = list(dict.fromkeys(supplied_gaps + detected))
    improvement_plan = [f"Address gap: {gap}" for gap in gaps] or ["No structural gaps detected from the described steps"]
    return {
        "kind": "workflow_assessment",
        "steps": steps,
        "workflow_map": [{"order": index, "step": step} for index, step in enumerate(steps, start=1)],
        "gaps": gaps,
        "improvement_plan": improvement_plan,
        "implementation_included": False,
        "scope": str(inputs.get("scope") or "Described process only"),
    }


def build_research_deliverable(inputs: dict[str, Any]) -> dict[str, Any]:
    sources = [str(source).strip() for source in (inputs.get("sources") or []) if str(source).strip()]
    if not sources:
        raise DeliverableError("Research deliverable requires cited sources.", code="sources_required")
    invalid = [source for source in sources if not source.startswith("https://")]
    if invalid:
        raise DeliverableError("Research sources must be https URLs.", code="sources_https_required")
    findings = [str(item).strip() for item in (inputs.get("findings") or []) if str(item).strip()]
    if not findings:
        findings = [f"Cited public source recorded for owner review: {source}" for source in sources]
    banned = ("market size", "guaranteed ranking", "we surveyed")
    for finding in findings:
        lowered = finding.lower()
        if any(token in lowered for token in banned) and not inputs.get("owner_verified_external_stat"):
            raise DeliverableError(
                "Unverified market statistics cannot be included in a research deliverable.",
                code="unverified_claim",
            )
    return {
        "kind": "research",
        "sources": sources,
        "findings": findings,
        "unverified_statistics_omitted": True,
        "fabricated": False,
    }


def build_deliverable(kind: str, inputs: dict[str, Any]) -> dict[str, Any]:
    builders = {
        "website_assessment": build_website_assessment,
        "spreadsheet_reconciliation": build_spreadsheet_reconciliation,
        "workflow_assessment": build_workflow_assessment,
        "research": build_research_deliverable,
    }
    builder = builders.get(kind)
    if builder is None:
        raise DeliverableError("Unsupported deliverable kind.", code="unsupported_deliverable")
    return builder(inputs)
