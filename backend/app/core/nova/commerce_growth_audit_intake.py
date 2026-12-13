"""Owner-authenticated growth audit customer intake. No messaging or network."""
import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import timezone
from urllib.parse import urlsplit

from .commerce_growth_audit_retrieval import assert_public_hostname
from .commerce_growth_service_offers import AUDIT_ONE_TIME_MINOR, MONTHLY_MARKETING_MINOR

_ALLOWED_OFFERS = frozenset(
    {"growth_website_audit_49", "growth_monthly_marketing_99"}
)
_MAX_PATHS = 10
_MAX_QUESTIONS = 30
_MIN_QUESTIONS = 3
_MAX_COMPETITORS = 10


def _scope(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError("Invalid owner scope")
    return value


def _clean_site_root(site_url):
    if not isinstance(site_url, str) or not 1 <= len(site_url) <= 2048:
        raise ValueError("Invalid site URL")
    if any(c.isspace() or ord(c) < 32 or c == "\\" for c in site_url):
        raise ValueError("Invalid site URL characters")
    parsed = urlsplit(site_url)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError("Clean HTTPS site root required")
    host = assert_public_hostname(parsed.hostname)
    return host, site_url.rstrip("/") + "/"


def _page_path(value, *, host):
    if not isinstance(value, str) or not value.startswith("/") or value == "//":
        raise ValueError("Invalid page path")
    if "?" in value or "#" in value or any(c.isspace() or ord(c) < 32 for c in value):
        raise ValueError("Invalid page path characters")
    if len(value) > 512:
        raise ValueError("Page path too long")
    full = f"https://{host}{value if value != '/' else '/'}"
    parsed = urlsplit(full)
    if parsed.hostname.casefold() != host:
        raise ValueError("Page path host mismatch")
    return value if value != "" else "/"


def _question(value):
    if not isinstance(value, str):
        raise ValueError("Invalid question")
    question = " ".join(value.split())
    if not 10 <= len(question) <= 250:
        raise ValueError("Bounded question required")
    return question


def _competitor_url(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 2048:
        raise ValueError("Invalid competitor URL")
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.port not in (None, 443)
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Clean HTTPS competitor URL required")
    assert_public_hostname(parsed.hostname)
    return value.rstrip("/") + ("/" if parsed.path in ("", "/") else parsed.path)


@dataclass(frozen=True)
class GrowthAuditCustomerRequest:
    request_id: str
    customer_ref: str
    site_url: str
    page_paths: tuple
    question_texts: tuple
    competitor_urls: tuple
    offer_id: str


class GrowthAuditIntakeStore:
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Persistent path required")
        with closing(self._connect()) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS growth_audit_intake (
                scope TEXT NOT NULL,
                request_id TEXT NOT NULL,
                customer_ref TEXT NOT NULL,
                site_host TEXT NOT NULL,
                site_url TEXT NOT NULL,
                payload TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY(scope, request_id))"""
            )

    def _connect(self):
        return sqlite3.connect(self.path, timeout=5)

    @staticmethod
    def normalize_request(raw):
        if not isinstance(raw, GrowthAuditCustomerRequest):
            raise ValueError("Customer request required")
        request_id = raw.request_id.strip()
        customer_ref = raw.customer_ref.strip()
        if not 8 <= len(request_id) <= 64 or not request_id.isalnum():
            raise ValueError("Invalid request identifier")
        if not 4 <= len(customer_ref) <= 64:
            raise ValueError("Invalid customer reference")
        host, site_url = _clean_site_root(raw.site_url)
        if raw.offer_id not in _ALLOWED_OFFERS:
            raise ValueError("Unknown service offer")
        if not isinstance(raw.page_paths, tuple) or not 1 <= len(raw.page_paths) <= _MAX_PATHS:
            raise ValueError("One to ten page paths required")
        paths = tuple(_page_path(p, host=host) for p in raw.page_paths)
        if len(set(paths)) != len(paths):
            raise ValueError("Duplicate page path")
        if (
            not isinstance(raw.question_texts, tuple)
            or not _MIN_QUESTIONS <= len(raw.question_texts) <= _MAX_QUESTIONS
        ):
            raise ValueError("Three to thirty questions required")
        questions = tuple(_question(q) for q in raw.question_texts)
        if len({q.casefold() for q in questions}) != len(questions):
            raise ValueError("Duplicate question")
        if not isinstance(raw.competitor_urls, tuple) or len(raw.competitor_urls) > _MAX_COMPETITORS:
            raise ValueError("Too many competitor URLs")
        competitors = tuple(_competitor_url(u) for u in raw.competitor_urls)
        if len(set(competitors)) != len(competitors):
            raise ValueError("Duplicate competitor URL")
        return GrowthAuditCustomerRequest(
            request_id=request_id,
            customer_ref=customer_ref,
            site_url=site_url,
            page_paths=paths,
            question_texts=questions,
            competitor_urls=competitors,
            offer_id=raw.offer_id,
        )

    def record_intake(self, *, authorized_scope, owner_authenticated, request, now):
        _scope(authorized_scope)
        if owner_authenticated is not True:
            raise ValueError("Owner authentication required")
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware time required")
        normalized = self.normalize_request(request)
        stamp = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        host, _ = _clean_site_root(normalized.site_url)
        payload = json.dumps(
            {
                "request_id": normalized.request_id,
                "customer_ref": normalized.customer_ref,
                "site_url": normalized.site_url,
                "page_paths": list(normalized.page_paths),
                "question_texts": list(normalized.question_texts),
                "competitor_urls": list(normalized.competitor_urls),
                "offer_id": normalized.offer_id,
                "proposed_price_minor": (
                    AUDIT_ONE_TIME_MINOR
                    if normalized.offer_id == "growth_website_audit_49"
                    else MONTHLY_MARKETING_MINOR
                ),
            },
            sort_keys=True,
            allow_nan=False,
        )
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            exists = db.execute(
                "SELECT 1 FROM growth_audit_intake WHERE scope=? AND request_id=?",
                (authorized_scope, normalized.request_id),
            ).fetchone()
            if exists:
                return {"status": "DUPLICATE_SUPPRESSED", "request_id": normalized.request_id}
            db.execute(
                """INSERT INTO growth_audit_intake
                (scope,request_id,customer_ref,site_host,site_url,payload,status,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    authorized_scope,
                    normalized.request_id,
                    normalized.customer_ref,
                    host,
                    normalized.site_url,
                    payload,
                    "INTAKE_RECEIVED",
                    stamp,
                    stamp,
                ),
            )
        return {
            "status": "INTAKE_RECEIVED",
            "request_id": normalized.request_id,
            "offer_id": normalized.offer_id,
            "site_host": host,
            "live_messaging_performed": False,
            "customer_notified": False,
            "billing_authorized": False,
        }

    def get_request(self, *, authorized_scope, request_id):
        _scope(authorized_scope)
        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError("Request identifier required")
        with closing(self._connect()) as db:
            row = db.execute(
                """SELECT payload, status, site_host, created_at, updated_at
                FROM growth_audit_intake WHERE scope=? AND request_id=?""",
                (authorized_scope, request_id.strip()),
            ).fetchone()
        if not row:
            raise ValueError("Unknown intake request")
        payload, status, site_host, created_at, updated_at = row
        doc = json.loads(payload)
        return {
            "status": status,
            "site_host": site_host,
            "created_at": created_at,
            "updated_at": updated_at,
            "request": doc,
        }

    def update_status(self, *, authorized_scope, request_id, status, now):
        _scope(authorized_scope)
        if not isinstance(status, str) or not status.strip():
            raise ValueError("Status required")
        if now.utcoffset() is None:
            raise ValueError("Timezone-aware time required")
        stamp = now.astimezone(timezone.utc).isoformat(timespec="microseconds")
        with closing(self._connect()) as db, db:
            cursor = db.execute(
                "UPDATE growth_audit_intake SET status=?, updated_at=? WHERE scope=? AND request_id=?",
                (status, stamp, authorized_scope, request_id),
            )
            if cursor.rowcount != 1:
                raise ValueError("Unknown intake request")