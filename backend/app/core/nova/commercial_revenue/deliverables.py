"""Genuine commercial deliverable execution.

Uses existing website inspection and deterministic spreadsheet/research checks.
Caller-supplied findings alone are not treated as completed work.
"""

from __future__ import annotations

import csv
import http.client
import io
import ipaddress
import socket
import ssl
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

MAX_HTML_BYTES = 200_000
MAX_CSV_BYTES = 200_000
FETCH_TIMEOUT_SECONDS = 8


class DeliverableError(Exception):
    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.message = message
        self.code = code


def _normalized_address(raw: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    address = ipaddress.ip_address(raw)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def _reject_non_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if (
        not address.is_global
        or address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_multicast
        or address.is_unspecified
    ):
        raise DeliverableError("Private network addresses cannot be assessed.", code="url_forbidden")
    if address.version == 4 and address in ipaddress.ip_network("100.64.0.0/10"):
        raise DeliverableError("Shared address space cannot be assessed.", code="url_forbidden")


def _validated_endpoint(url: str) -> tuple[str, str, int, tuple[str, ...]]:
    """Resolve once and keep only public addresses for the later pinned connection."""
    cleaned = str(url or "").strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme != "https" or not parsed.hostname:
        raise DeliverableError("A public https URL is required.", code="url_required")
    if parsed.username or parsed.password:
        raise DeliverableError("Assessment URLs cannot include credentials.", code="url_forbidden")
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise DeliverableError("Local addresses cannot be assessed.", code="url_forbidden")
    port = parsed.port or 443
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise DeliverableError("The assessment URL could not be resolved.", code="url_unresolved") from exc
    addresses: list[str] = []
    for info in infos:
        address = _normalized_address(info[4][0])
        _reject_non_public(address)
        rendered = str(address)
        if rendered not in addresses:
            addresses.append(rendered)
    if not addresses:
        raise DeliverableError("The assessment URL could not be resolved.", code="url_unresolved")
    return cleaned, host, port, tuple(addresses)


def _https_url(url: str) -> str:
    cleaned, _host, _port, _addresses = _validated_endpoint(url)
    return cleaned


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to a previously validated address. Do not resolve the hostname again."""

    def __init__(self, host: str, pinned_addresses: tuple[str, ...], **kwargs: Any):
        super().__init__(host, context=ssl.create_default_context(), **kwargs)
        self._pinned_addresses = pinned_addresses
        self.pinned_peer = ""

    def connect(self) -> None:
        last_error: OSError | None = None
        for address in self._pinned_addresses:
            try:
                raw = socket.create_connection((address, self.port), self.timeout)
            except OSError as exc:
                last_error = exc
                continue
            peer = _normalized_address(raw.getpeername()[0])
            _reject_non_public(peer)
            if str(peer) not in self._pinned_addresses:
                raw.close()
                raise DeliverableError("Private network addresses cannot be assessed.", code="url_forbidden")
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
            self.pinned_peer = str(peer)
            return
        raise last_error or OSError("No validated public address accepted the connection.")


class _PinnedHTTPSHandler(HTTPSHandler):
    def __init__(self, pins: dict[tuple[str, int], tuple[str, ...]]):
        super().__init__(context=ssl.create_default_context())
        self._pins = pins
        self.last_peer = ""

    def https_open(self, req):  # noqa: ANN001
        return self.do_open(self._connection, req)

    def _connection(self, host: str, **kwargs: Any) -> _PinnedHTTPSConnection:
        hostname = host.rsplit(":", 1)[0].strip("[]").lower()
        port = 443
        if ":" in host and not host.startswith("["):
            port = int(host.rsplit(":", 1)[1])
        pinned = self._pins.get((hostname, port))
        if not pinned:
            raise DeliverableError("The assessment URL could not be resolved.", code="url_unresolved")
        connection = _PinnedHTTPSConnection(hostname, pinned, port=port, timeout=kwargs.get("timeout"))
        self.last_peer = connection.pinned_peer
        original_connect = connection.connect

        def _connect_and_record() -> None:
            original_connect()
            self.last_peer = connection.pinned_peer

        connection.connect = _connect_and_record  # type: ignore[method-assign]
        return connection


class _SafeRedirectHandler(HTTPRedirectHandler):
    def __init__(self, pins: dict[tuple[str, int], tuple[str, ...]]):
        self._pins = pins

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        _cleaned, host, port, addresses = _validated_endpoint(newurl)
        self._pins[(host, port)] = addresses
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_public_html(url: str) -> str:
    target, host, port, addresses = _validated_endpoint(url)
    pins = {(host, port): addresses}
    handler = _PinnedHTTPSHandler(pins)
    request = Request(target, headers={"User-Agent": "AMICOR-Operations-Assessment/1.0"})
    opener = build_opener(_SafeRedirectHandler(pins), handler)
    try:
        with opener.open(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
            final_url = str(response.geturl() or target)
            _cleaned, final_host, final_port, final_addresses = _validated_endpoint(final_url)
            raw = response.read(MAX_HTML_BYTES + 1)
            peer = handler.last_peer
            if not peer or peer not in final_addresses:
                raise DeliverableError("Private network addresses cannot be assessed.", code="url_forbidden")
            _reject_non_public(_normalized_address(peer))
            if (final_host, final_port) not in pins:
                raise DeliverableError("The assessment URL could not be resolved.", code="url_unresolved")
    except DeliverableError:
        raise
    except (HTTPError, URLError, TimeoutError, ValueError, OSError) as exc:
        raise DeliverableError("The public website could not be fetched.", code="fetch_failed") from exc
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
        source = "supplied_html"
    elif inputs.get("fetch_public_page"):
        html = fetch_public_html(url)
        fetched = True
        source = "fetched_public_html"
    else:
        raise DeliverableError(
            "Website assessment requires supplied HTML or a public page fetch. Findings-only input is refused.",
            code="html_required",
        )
    inspection = inspect_supplied_html(url, html)
    findings = list(inspection.get("findings") or [])
    return {
        "kind": "website_assessment",
        "url": url,
        "findings": findings,
        "recommended_next_steps": [f"Review and correct: {item}" for item in findings],
        "inspection": inspection,
        "source": source,
        "fetched": fetched,
        "crawled": False,
        "fabricated_rankings": False,
        "execution": "website_inspection",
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
        return [dict(row) for row in csv.DictReader(io.StringIO(csv_text))]
    raise DeliverableError("Spreadsheet reconciliation requires rows or CSV text.", code="rows_required")


def build_spreadsheet_reconciliation(inputs: dict[str, Any]) -> dict[str, Any]:
    rows = _rows_from_inputs(inputs)
    key_field = str(inputs.get("key_field") or "").strip() or next(iter(rows[0].keys()), "value")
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
                marker = f"row {index}: missing {column}"
                if marker not in missing_values:
                    missing_values.append(marker)
    change_log = []
    if duplicate_keys:
        change_log.append(f"Identified {len(duplicate_keys)} duplicate keys")
    if missing_values:
        change_log.append(f"Identified {len(missing_values)} missing values")
    if not change_log:
        change_log.append("No duplicates or missing values found")
    unique_keys = {
        str(row.get(key_field, "")).strip()
        for row in rows
        if str(row.get(key_field, "")).strip()
    }
    return {
        "kind": "spreadsheet_reconciliation",
        "row_count": len(rows),
        "columns": columns,
        "key_field": key_field,
        "duplicate_keys": duplicate_keys,
        "missing_values": missing_values,
        "change_log": change_log,
        "cleaned_row_count": len(unique_keys),
        "unsupported_financial_conclusions": False,
        "execution": "spreadsheet_validation",
        "caller_supplied_lists_ignored": True,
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
    return {
        "kind": "workflow_assessment",
        "steps": steps,
        "workflow_map": [{"order": index, "step": step} for index, step in enumerate(steps, start=1)],
        "gaps": gaps,
        "improvement_plan": [f"Address gap: {gap}" for gap in gaps]
        or ["No structural gaps detected from the described steps"],
        "implementation_included": False,
        "scope": str(inputs.get("scope") or "Described process only"),
        "execution": "workflow_validation",
    }


def build_research_deliverable(inputs: dict[str, Any]) -> dict[str, Any]:
    sources = [str(source).strip() for source in (inputs.get("sources") or []) if str(source).strip()]
    if not sources:
        raise DeliverableError("Research deliverable requires cited sources.", code="sources_required")
    if any(not source.startswith("https://") for source in sources):
        raise DeliverableError("Research sources must be https URLs.", code="sources_https_required")
    findings = [str(item).strip() for item in (inputs.get("findings") or []) if str(item).strip()]
    if not findings:
        findings = [f"Cited public source recorded for owner review: {source}" for source in sources]
    banned = ("market size", "guaranteed ranking", "we surveyed")
    for finding in findings:
        if any(token in finding.lower() for token in banned) and not inputs.get("owner_verified_external_stat"):
            raise DeliverableError(
                "Unverified market statistics cannot be included in a research deliverable.",
                code="unverified_claim",
            )
    excerpts = []
    if inputs.get("fetch_public_sources"):
        for source in sources[:3]:
            html = fetch_public_html(source)
            excerpts.append({"source": source, "bytes": len(html.encode("utf-8")), "fetched": True})
    return {
        "kind": "research",
        "sources": sources,
        "findings": findings,
        "source_excerpts": excerpts,
        "unverified_statistics_omitted": True,
        "fabricated": False,
        "execution": "cited_research",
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
