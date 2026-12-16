"""Signed Work & Revenue HQ evidence publishing with durable outbox recovery.

Publishes aggregate cycle evidence to AMICOR HQ. Never logs full URLs with
query secrets — only coarse WR_HQ_EVIDENCE_* status tokens.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

EVIDENCE_PATH = "/api/nova/work/enterprise/work-revenue-evidence"
ALLOWED_HQ_HOSTS = frozenset(
    {
        "nova-central-intelligence-staging.onrender.com",
        "nova-central-intelligence.onrender.com",
    }
)
OUTBOX_CAP = 24
REQUEST_TIMEOUT_SECONDS = 60
MAX_ATTEMPTS = 3
RETRYABLE_HTTP_CODES = frozenset({429, 502, 503, 504})
_SAFE_PERIOD_RE = re.compile(r"[^A-Za-z0-9._-]+")
_KEY_RE = re.compile(r"[0-9a-f]{64}")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: ANN002, ANN003
        return None


def resolve_evidence_url(
    *,
    explicit_url: str | None = None,
    enterprise_api_base: str | None = None,
) -> str | None:
    """Resolve HTTPS HQ evidence URL against the AMICOR allowlist.

    Prefer NOVA_WORK_REVENUE_EVIDENCE_URL; else append the evidence path to
    NOVA_ENTERPRISE_API_BASE. Returns None when missing or not allowlisted.
    """
    raw = (explicit_url if explicit_url is not None else os.getenv("NOVA_WORK_REVENUE_EVIDENCE_URL", "")).strip()
    if not raw:
        base = (
            enterprise_api_base
            if enterprise_api_base is not None
            else os.getenv("NOVA_ENTERPRISE_API_BASE", "")
        ).strip().rstrip("/")
        if not base:
            return None
        raw = f"{base}{EVIDENCE_PATH}"
    parsed = urlparse(raw)
    if parsed.scheme != "https" or not parsed.hostname:
        return None
    if parsed.hostname not in ALLOWED_HQ_HOSTS:
        return None
    if parsed.username or parsed.password:
        return None
    return raw


def outbox_dir(*, for_tests: Path | None = None) -> Path:
    """Durable undelivered-evidence directory (no secrets in path names)."""
    if for_tests is not None:
        root = Path(for_tests)
        root.mkdir(parents=True, exist_ok=True)
        return root
    configured = (os.getenv("NOVA_WORK_INPUT_DIR") or "").strip()
    if configured:
        root = Path(configured).resolve().parent / "hq_evidence_outbox"
    elif Path("/data/onboarding_docs").exists():
        root = Path("/data/onboarding_docs/nova_work_hq_evidence_outbox")
    else:
        root = Path(tempfile.gettempdir()) / "amicor_nova_work_hq_evidence_outbox"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _safe_period_name(period: str) -> str:
    cleaned = _SAFE_PERIOD_RE.sub("_", (period or "").strip())[:120]
    return cleaned or "unknown_period"


def outbox_path_for(period: str, *, directory: Path | None = None) -> Path:
    root = directory if directory is not None else outbox_dir()
    return root / f"{_safe_period_name(period)}.json"


def trim_outbox(directory: Path, *, cap: int = OUTBOX_CAP) -> int:
    """Keep only the newest ``cap`` undelivered period files. Returns drop count."""
    files = sorted(
        (p for p in directory.glob("*.json") if p.is_file()),
        key=lambda p: p.name,
    )
    if len(files) <= cap:
        return 0
    dropped = files[: len(files) - cap]
    for path in dropped:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    if dropped:
        print("WR_HQ_EVIDENCE_OUTBOX_TRIMMED", flush=True)
    return len(dropped)


def write_outbox_entry(
    *,
    period: str,
    observed_at: str,
    raw_body: bytes,
    signature: str,
    directory: Path | None = None,
) -> Path:
    root = directory if directory is not None else outbox_dir()
    root.mkdir(parents=True, exist_ok=True)
    path = outbox_path_for(period, directory=root)
    payload = {
        "period": period,
        "observed_at": observed_at,
        "signature": signature,
        "body": raw_body.decode("utf-8"),
    }
    path.write_text(json.dumps(payload, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    trim_outbox(root)
    return path


def _load_outbox_entry(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    body = data.get("body")
    signature = data.get("signature")
    period = data.get("period")
    if not isinstance(body, str) or not isinstance(signature, str) or not isinstance(period, str):
        return None
    if not re.fullmatch(r"[0-9a-f]{64}", signature):
        return None
    return data


def _is_retryable_url_error(exc: urllib.error.URLError) -> bool:
    reason = exc.reason
    if isinstance(reason, ConnectionRefusedError):
        return True
    if isinstance(reason, TimeoutError):
        return True
    # urllib may wrap socket.timeout / TimeoutError under various reason types.
    name = type(reason).__name__ if reason is not None else ""
    if name in {"timeout", "TimeoutError", "socket.timeout"}:
        return True
    if isinstance(reason, OSError) and getattr(reason, "errno", None) in {110, 60}:  # ETIMEDOUT
        return True
    text = str(reason or exc).lower()
    return "timed out" in text or "timeout" in text


def post_signed_evidence(
    *,
    url: str,
    raw_body: bytes,
    signature: str,
    opener: Any | None = None,
    sleep: Any = time.sleep,
) -> bool:
    """POST signed evidence. Returns True only when HQ responds accepted:true.

    Retries ConnectionRefused, HTTP 429/502/503/504, and urllib timeouts up to
    MAX_ATTEMPTS with exponential backoff. Does not retry 400/401/403.
    """
    request = urllib.request.Request(
        url,
        data=raw_body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Nova-Evidence-Signature": signature,
        },
    )
    http = opener or urllib.request.build_opener(NoRedirect())
    last_error: BaseException | None = None
    for attempt in range(MAX_ATTEMPTS):
        try:
            with http.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                result = json.loads(response.read(2048))
                if response.status == 200 and result.get("accepted") is True:
                    # Idempotent receiver may set duplicate:true for same period+payload.
                    print("WR_HQ_EVIDENCE_ACCEPTED", flush=True)
                    return True
                raise ValueError("not accepted")
        except urllib.error.HTTPError as exc:
            print(f"WR_HQ_EVIDENCE_HTTP_{exc.code}", flush=True)
            last_error = exc
            if exc.code not in RETRYABLE_HTTP_CODES or attempt == MAX_ATTEMPTS - 1:
                break
            sleep(2 ** (attempt + 1))
        except TimeoutError as exc:
            last_error = exc
            if attempt == MAX_ATTEMPTS - 1:
                break
            sleep(2 ** (attempt + 1))
        except urllib.error.URLError as exc:
            last_error = exc
            if not _is_retryable_url_error(exc) or attempt == MAX_ATTEMPTS - 1:
                break
            sleep(2 ** (attempt + 1))
        except Exception as exc:  # noqa: BLE001 — delivery must never raise into cycle
            last_error = exc
            break
    if last_error is not None:
        raise last_error
    return False


def drain_outbox(
    *,
    url: str,
    directory: Path | None = None,
    opener: Any | None = None,
    sleep: Any = time.sleep,
) -> int:
    """Deliver oldest undelivered outbox entries first. Delete only on accepted."""
    root = directory if directory is not None else outbox_dir()
    if not root.exists():
        return 0
    delivered = 0
    for path in sorted(p for p in root.glob("*.json") if p.is_file()):
        entry = _load_outbox_entry(path)
        if entry is None:
            continue
        raw = entry["body"].encode("utf-8")
        try:
            ok = post_signed_evidence(
                url=url,
                raw_body=raw,
                signature=entry["signature"],
                opener=opener,
                sleep=sleep,
            )
        except Exception:
            # Stop draining on first hard failure so newer local publish can still run.
            print("WR_HQ_EVIDENCE_DELIVERY_UNAVAILABLE", flush=True)
            break
        if ok:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
            delivered += 1
        else:
            break
    return delivered


def build_signed_payload(evidence: dict[str, Any], key_hex: str) -> tuple[bytes, str, str, str] | None:
    """Return (raw, signature, period, observed_at) when evidence is eligible."""
    try:
        db = evidence["database_identity"]
        persisted = evidence["persistent_execution_records"]
        q = evidence["mandatory_qualification_results"]
        counts = q["qualification_counts"] if q["selected_count"] else {}
        external = evidence["external_submission"]
        if (
            evidence["cycle_status"] != "STAGING_CYCLE_COMPLETED"
            or not db["verified"]
            or not db["owner_verified"]
            or persisted["period_marker_count"] != 1
            or persisted["period_marker_status"] != "PREPARED"
            or external["enabled"]
            or external["cycle_external_submission"]
            or external["env_nova_v3_external_submission_enabled"]
        ):
            print("WR_HQ_EVIDENCE_NOT_ELIGIBLE", flush=True)
            return None
        period = evidence["scheduler_execution_period"]
        observed_at = evidence["emitted_at"]
        payload = {
            "period": period,
            "observed_at": observed_at,
            "source_status": evidence["live_search_status"],
            "stored": persisted["stored_live_opportunities"],
            "observed": sum(evidence["source_discovery_counts"].values()),
            "selected": q["selected_count"],
            "qualified": counts.get("QUALIFIED", 0),
            "needs_review": counts.get("NEEDS_OWNER_REVIEW", 0),
            "ready": q["ready_for_owner_review_count"],
            "persisted": persisted["persisted_rows"],
            "sam_http": evidence["federal_discovery"]["http_status"],
            "external_submission": False,
        }
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        signature = hmac.new(bytes.fromhex(key_hex), raw, hashlib.sha256).hexdigest()
        return raw, signature, str(period), str(observed_at)
    except Exception:
        print("WR_HQ_EVIDENCE_NOT_ELIGIBLE", flush=True)
        return None


def publish_hq_evidence(
    evidence: dict[str, Any],
    *,
    outbox_directory: Path | None = None,
    opener: Any | None = None,
    sleep: Any = time.sleep,
) -> None:
    """Publish signed aggregate evidence; queue undelivered reports durably."""
    key = os.getenv("NOVA_WORK_REVENUE_EVIDENCE_KEY", "")
    if os.getenv("NOVA_WORK_REVENUE_EVIDENCE_BRIDGE_ENABLED") != "true":
        return
    if not _KEY_RE.fullmatch(key):
        print("WR_HQ_EVIDENCE_CONFIGURATION_REQUIRED", flush=True)
        return
    url = resolve_evidence_url()
    if not url:
        print("WR_HQ_EVIDENCE_CONFIGURATION_REQUIRED", flush=True)
        return

    directory = outbox_directory if outbox_directory is not None else outbox_dir()
    try:
        drain_outbox(url=url, directory=directory, opener=opener, sleep=sleep)
    except Exception:
        print("WR_HQ_EVIDENCE_DELIVERY_UNAVAILABLE", flush=True)

    signed = build_signed_payload(evidence, key)
    if signed is None:
        return
    raw, signature, period, observed_at = signed
    try:
        ok = post_signed_evidence(
            url=url,
            raw_body=raw,
            signature=signature,
            opener=opener,
            sleep=sleep,
        )
        if ok:
            return
        write_outbox_entry(
            period=period,
            observed_at=observed_at,
            raw_body=raw,
            signature=signature,
            directory=directory,
        )
        print("WR_HQ_EVIDENCE_DELIVERY_UNAVAILABLE", flush=True)
    except Exception:
        write_outbox_entry(
            period=period,
            observed_at=observed_at,
            raw_body=raw,
            signature=signature,
            directory=directory,
        )
        print("WR_HQ_EVIDENCE_DELIVERY_UNAVAILABLE", flush=True)
