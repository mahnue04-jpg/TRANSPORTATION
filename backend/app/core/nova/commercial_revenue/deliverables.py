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
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

MAX_HTML_BYTES = 200_000
MAX_CSV_BYTES = 200_000
FETCH_TIMEOUT_SECONDS = 8
MAX_REDIRECTS = 3
_REDIRECT_CODES = {301, 302, 303, 307, 308}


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
    if parsed.username or parsed.password:
        raise DeliverableError("Assessment URLs cannot include credentials.", code="url_forbidden")
    try:
        port = parsed.port
    except ValueError as exc:
        raise DeliverableError("Assessment URLs must use a valid HTTPS port.", code="url_forbidden") from exc
    if port not in {None, 443}:
        raise DeliverableError("Assessment URLs must use the default HTTPS port.", code="url_forbidden")
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise DeliverableError("Local addresses cannot be assessed.", code="url_forbidden")
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise DeliverableError("The assessment URL could not be resolved.", code="url_unresolved") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_multicast
            or address.is_unspecified
        ):
            raise DeliverableError("Private network addresses cannot be assessed.", code="url_forbidden")
    return cleaned


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        return None


def fetch_public_html(url: str) -> str:
    current = _https_url(url)
    opener = build_opener(_NoRedirect)
    for _ in range(MAX_REDIRECTS + 1):
        request = Request(current, headers={"User-Agent": "AMICOR-Operations-Assessment/1.0"})
        try:
            response = opener.open(request, timeout=FETCH_TIMEOUT_SECONDS)  # noqa: S310 - each hop is revalidated
        except HTTPError as exc:
            if exc.code in _REDIRECT_CODES:
                location = str(exc.headers.get("Location") or "").strip()
                if not location:
                    raise DeliverableError("The public website redirect was incomplete.", code="fetch_failed") from exc
                current = _https_url(urljoin(current, location))
                continue
            raise DeliverableError("The public website could not be fetched.", code="fetch_failed") from exc
        except DeliverableError:
            raise
        except Exception as exc:
            raise DeliverableError("The public website could not be fetched.", code="fetch_failed") from exc
        with response:
            final_url = str(response.geturl() or current)
            if final_url != current:
                _https_url(final_url)
            raw = response.read(MAX_HTML_BYTES + 1)
        if len(raw) > MAX_HTML_BYTES:
            raise DeliverableError("Fetched HTML exceeds the inspection size limit.", code="html_too_large")
        return raw.decode("utf-8", errors="replace")
    raise DeliverableError("The public website redirected too many times.", code="redirect_limit")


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
    cleaned_rows: list[dict[str, Any]] = []
    kept_keys: set[str] = set()
    columns = sorted({column for row in rows for column in row})
    for index, row in enumerate(rows, start=1):
        key = str(row.get(key_field, "")).strip()
        if not key:
            missing_values.append(f"row {index}: missing {key_field}")
            cleaned_rows.append(dict(row))
        else:
            seen[key] = seen.get(key, 0) + 1
            if seen[key] == 2:
                duplicate_keys.append(key)
            if key not in kept_keys:
                kept_keys.add(key)
                cleaned_rows.append(dict(row))
        for column in columns:
            if column == key_field:
                continue
            value = row.get(column)
            if value is None or str(value).strip() == "":
                missing_values.append(f"row {index}: missing {column}")
    change_log = []
    if duplicate_keys:
        removed = len(rows) - len(cleaned_rows)
        change_log.append(f"Identified {len(duplicate_keys)} duplicate keys")
        change_log.append(f"Removed {removed} duplicate rows and kept the first row for each key")
    if missing_values:
        change_log.append(f"Identified {len(missing_values)} missing values")
    if not change_log:
        change_log.append("No duplicates or missing values found")
        cleaned_rows = [dict(row) for row in rows]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in cleaned_rows:
        writer.writerow({column: row.get(column, "") for column in columns})
    return {
        "kind": "spreadsheet_reconciliation",
        "row_count": len(rows),
        "columns": columns,
        "key_field": key_field,
        "duplicate_keys": duplicate_keys,
        "missing_values": missing_values,
        "change_log": change_log,
        "cleaned_rows": cleaned_rows,
        "cleaned_csv": buffer.getvalue(),
        "cleaned_row_count": len(cleaned_rows),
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
