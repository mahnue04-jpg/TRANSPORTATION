"""Work & Revenue discovery source adapters — mocked HTTP only.

No live network. No invented listings. No auto-submit / buyer contact.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.core.nova.work_revenue.discovery.base import (
    SOURCE_AUTH_REQUIRED,
    SOURCE_NO_RESULTS,
    SOURCE_OK,
    SOURCE_UNAVAILABLE,
    NormalizedOpportunity,
    dedupe_opportunities,
    listing_has_application_fee,
    opportunity_dedupe_key,
)
from app.core.nova.work_revenue.discovery.commercial_buyers import (
    CommercialBuyersDiscoverySource,
    parse_commercial_rfp_item,
)
from app.core.nova.work_revenue.discovery.contractor_boards import (
    ContractorBoardsDiscoverySource,
    exclude_fee_listings,
    parse_remotive_job,
    partition_engagement,
)
from app.core.nova.work_revenue.discovery.international import (
    InternationalDiscoverySource,
    extract_international_flags,
    parse_world_bank_notice,
    parse_world_bank_payload,
    suggest_route_for_flags,
)
from app.core.nova.work_revenue.discovery.registry import (
    clear_registry,
    list_discovery_sources,
    register_default_sources,
    run_global_discovery,
    sources_for_slot,
)
from app.core.nova.work_revenue.discovery.sam_gov import (
    SamGovDiscoverySource,
    parse_sam_opportunity,
    sam_gov_key_configured,
)


FAKE_SAM_KEY = "test-sam-gov-key-do-not-use"


class _FakeResponse:
    def __init__(self, *, status_code: int = 200, payload: Any = None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text if text or payload is None else ""

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class _FakeClient:
    def __init__(self, response: _FakeResponse | None = None, *, handler=None, **_kwargs):
        self._response = response
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, params=None, headers=None):
        self.calls.append({"url": url, "params": dict(params or {}), "headers": dict(headers or {})})
        if self._handler:
            return self._handler(url, params=params, headers=headers)
        return self._response or _FakeResponse(status_code=500, text="missing stub")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("SAM_GOV_API_KEY", raising=False)
    monkeypatch.delenv("MN_SWIFT_API_KEY", raising=False)
    monkeypatch.delenv("MN_SWIFT_USERNAME", raising=False)
    monkeypatch.delenv("MN_SWIFT_PASSWORD", raising=False)
    monkeypatch.delenv("MN_SWIFT_API_URL", raising=False)
    monkeypatch.delenv("UNGM_API_KEY", raising=False)
    monkeypatch.delenv("UNGM_USERNAME", raising=False)
    monkeypatch.delenv("UNGM_PASSWORD", raising=False)
    monkeypatch.delenv("WR_COMMERCIAL_RFP_API_URL", raising=False)
    monkeypatch.delenv("WR_COMMERCIAL_RFP_API_KEY", raising=False)
    clear_registry()
    register_default_sources()
    yield
    clear_registry()


def _sam_notice(**overrides: Any) -> dict[str, Any]:
    base = {
        "noticeId": "abc123noticeid001",
        "title": "Remote Administrative Support and Document Preparation Services",
        "solicitationNumber": "fort-admin-26-001",
        "fullParentPathName": "DEPARTMENT OF COMMERCE.OFFICE OF THE SECRETARY",
        "postedDate": "2026-09-10",
        "type": "Solicitation",
        "typeOfSetAsideDescription": "Total Small Business Set-Aside (FAR 19.5)",
        "typeOfSetAside": "SBA",
        "responseDeadLine": "2026-10-15T17:00:00-04:00",
        "naicsCode": "561110",
        "active": "Yes",
        "description": "Digital administrative support and document preparation for small business set-aside.",
        "placeOfPerformance": {
            "city": {"name": "Remote"},
            "state": {"name": "Nationwide"},
            "country": {"name": "UNITED STATES"},
        },
        "pointOfContact": [
            {"fullName": "Alex Contact", "email": "alex@example.invalid", "phone": "555-0100"}
        ],
        "award": None,
    }
    base.update(overrides)
    return base


def test_sam_missing_api_key_returns_auth_required() -> None:
    assert sam_gov_key_configured() is False
    result = SamGovDiscoverySource().run(query="administrative support", limit=5)
    assert result.status == SOURCE_AUTH_REQUIRED
    assert result.auth_required is True
    assert result.opportunities == []
    assert "SAM_GOV_API_KEY" in result.message


def test_commercial_missing_api_returns_source_unavailable() -> None:
    result = CommercialBuyersDiscoverySource().run(query="rfp software", limit=5)
    assert result.status == SOURCE_UNAVAILABLE
    assert result.opportunities == []
    assert "WR_COMMERCIAL_RFP_API_URL" in result.message


def test_mocked_sam_response_parsing(monkeypatch) -> None:
    monkeypatch.setenv("SAM_GOV_API_KEY", FAKE_SAM_KEY)
    payload = {
        "totalRecords": 2,
        "opportunitiesData": [
            _sam_notice(),
            _sam_notice(
                noticeId="construction999",
                title="Historic Office Renovation and Construction",
                description="On-site construction only.",
                naicsCode="236220",
            ),
        ],
    }
    client = _FakeClient(_FakeResponse(payload=payload))
    monkeypatch.setattr(
        "app.core.nova.work_revenue.discovery.sam_gov.httpx.Client",
        lambda *a, **k: client,
    )
    result = SamGovDiscoverySource().run(query="administrative support", limit=10)
    assert result.status == SOURCE_OK
    assert len(result.opportunities) == 1
    row = result.opportunities[0]
    assert row.source_id == "sam_gov"
    assert row.external_id == "abc123noticeid001"
    assert row.solicitation_id == "fort-admin-26-001"
    assert "COMMERCE" in (row.agency or "").upper()
    assert row.naics == "561110"
    assert row.set_aside
    assert row.response_deadline
    assert row.contacts and row.contacts[0]["email"] == "alex@example.invalid"
    assert row.compensation_known is False
    assert row.marked_qualified is False
    assert row.qualification_flags.get("qualified_from_keywords") is False
    assert FAKE_SAM_KEY not in row.source_url
    assert "api_key" not in client.calls[0]["params"] or client.calls[0]["params"]["api_key"] == FAKE_SAM_KEY


def test_sam_parse_helper_never_marks_qualified() -> None:
    row = parse_sam_opportunity(_sam_notice())
    assert row is not None
    assert row.marked_qualified is False


def test_mocked_world_bank_parsing() -> None:
    payload = {
        "procnotices": [
            {
                "id": "WB-1001",
                "title": "Digital records management consulting",
                "project_ctry": "Kenya",
                "url": "https://projects.worldbank.org/en/projects-operations/procurement-detail/WB-1001",
                "description": (
                    "Local presence required. Audited financial statements required. "
                    "Prior World Bank contract preferred."
                ),
                "deadline_date": "2026-11-01",
            },
            {
                "id": "WB-1002",
                "title": "Road paving and asphalt",
                "country": "Brazil",
                # Missing URL → rejected (no invented identity)
                "description": "Physical road works.",
            },
        ]
    }
    rows = parse_world_bank_payload(payload, limit=10)
    assert len(rows) == 1
    row = rows[0]
    assert row.source_id == "world_bank"
    assert row.external_id == "WB-1001"
    assert row.qualification_flags["local_presence_required"] is True
    assert row.qualification_flags["audited_financials_required"] is True
    assert row.suggested_route == "subcontract"
    assert row.marked_qualified is False


def test_world_bank_run_with_mocked_http(monkeypatch) -> None:
    payload = {
        "procnotices": [
            {
                "id": "WB-2001",
                "title": "Software workflow automation support",
                "borrower_name": "Ministry of Finance",
                "url": "https://projects.worldbank.org/procurement/WB-2001",
                "description": "Remote-friendly digital services. Citizenship required.",
            }
        ]
    }
    client = _FakeClient(_FakeResponse(payload=payload))
    monkeypatch.setattr(
        "app.core.nova.work_revenue.discovery.international.httpx.Client",
        lambda *a, **k: client,
    )
    result = InternationalDiscoverySource().run(query="software", limit=5)
    assert result.status == SOURCE_OK
    assert len(result.opportunities) == 1
    assert result.opportunities[0].qualification_flags["citizenship_required"] is True
    assert result.opportunities[0].suggested_route == "subcontract"
    assert "UNGM" in result.message


def test_ungm_without_auth_is_auth_required_in_message(monkeypatch) -> None:
    client = _FakeClient(_FakeResponse(payload={"procnotices": []}))
    monkeypatch.setattr(
        "app.core.nova.work_revenue.discovery.international.httpx.Client",
        lambda *a, **k: client,
    )
    result = InternationalDiscoverySource().run(query="consulting", limit=5)
    assert result.status == SOURCE_NO_RESULTS
    assert "UNGM" in result.message
    assert "registration" in result.message.lower() or "credentials" in result.message.lower()


def test_international_flag_helpers() -> None:
    flags = extract_international_flags(
        "Must be a citizen. Local office required. Audited financials required. Prior contracts required."
    )
    assert flags["citizenship_required"] is True
    assert flags["local_presence_required"] is True
    assert flags["audited_financials_required"] is True
    assert flags["prior_contract_required"] is True
    assert suggest_route_for_flags(flags) == "subcontract"
    assert parse_world_bank_notice({"title": "x"}) is None  # no URL


def test_contractor_board_employment_vs_contract_separation() -> None:
    contract = parse_remotive_job(
        {
            "id": 1,
            "title": "CRM cleanup contractor",
            "company_name": "Northwind",
            "url": "https://remotive.com/remote-jobs/crm-1",
            "description": "Independent contractor / 1099 project-based engagement.",
            "job_type": "contract",
            "salary": "$50/hr",
        }
    )
    employment = parse_remotive_job(
        {
            "id": 2,
            "title": "Remote office assistant",
            "company_name": "Coalition",
            "url": "https://remotive.com/remote-jobs/w2-1",
            "description": "Full-time employee W-2 staff role with benefits.",
            "job_type": "full_time",
        }
    )
    interview = parse_remotive_job(
        {
            "id": 3,
            "title": "Freelance writer",
            "company_name": "Studio",
            "url": "https://remotive.com/remote-jobs/interview-1",
            "description": "Freelance role. Owner interview and credential interview required.",
            "job_type": "freelance",
        }
    )
    assert contract is not None and contract.engagement_type == "contract"
    assert employment is not None and employment.engagement_type == "employment"
    assert interview is not None and interview.engagement_type == "owner_credential_interview"
    buckets = partition_engagement([contract, employment, interview])
    assert len(buckets["contract"]) == 1
    assert len(buckets["employment"]) == 1
    assert len(buckets["owner_credential_interview"]) == 1


def test_fee_to_apply_exclusion() -> None:
    fee_row = parse_remotive_job(
        {
            "id": 9,
            "title": "Paid board listing",
            "company_name": "PayToApply Co",
            "url": "https://remotive.com/remote-jobs/fee-1",
            "description": "You must pay a membership fee to apply. Fee to apply required.",
            "job_type": "contract",
        }
    )
    assert fee_row is None
    assert listing_has_application_fee("application fee required before submit") is True

    kept = NormalizedOpportunity(
        source_id="contractor_boards",
        title="Clean contract",
        buyer_name="Acme",
        source_url="https://remotive.com/remote-jobs/ok",
        description_snippet="Independent contractor. No upfront fee.",
        engagement_type="contract",
    )
    dropped = NormalizedOpportunity(
        source_id="contractor_boards",
        title="Paid apply",
        buyer_name="FeeCo",
        source_url="https://remotive.com/remote-jobs/paid",
        description_snippet="Fee to apply and paid registration required.",
        engagement_type="contract",
        fee_to_apply=True,
    )
    filtered = exclude_fee_listings([kept, dropped])
    assert [row.title for row in filtered] == ["Clean contract"]


def test_contractor_boards_mocked_http_filters_fees(monkeypatch) -> None:
    payload = {
        "jobs": [
            {
                "id": 1,
                "title": "Vendor spreadsheet cleanup",
                "company_name": "Northwind",
                "url": "https://remotive.com/remote-jobs/ok-1",
                "description": "Independent contractor project. No membership fee.",
                "job_type": "contract",
            },
            {
                "id": 2,
                "title": "Connects required role",
                "company_name": "PayWall",
                "url": "https://remotive.com/remote-jobs/fee-2",
                "description": "Connects required to apply. Paid registration.",
                "job_type": "contract",
            },
        ]
    }
    client = _FakeClient(_FakeResponse(payload=payload))
    monkeypatch.setattr(
        "app.core.nova.work_revenue.discovery.contractor_boards.httpx.Client",
        lambda *a, **k: client,
    )
    result = ContractorBoardsDiscoverySource().run(query="contractor", limit=10)
    assert result.status == SOURCE_OK
    assert len(result.opportunities) == 1
    assert result.opportunities[0].title == "Vendor spreadsheet cleanup"


def test_duplicate_prevention() -> None:
    a = NormalizedOpportunity(
        source_id="sam_gov",
        title="Admin support",
        buyer_name="DOC",
        source_url="https://sam.gov/opp/abc123/view?utm_source=x",
        external_id="abc123",
    )
    b = NormalizedOpportunity(
        source_id="sam_gov",
        title="Admin support copy",
        buyer_name="DOC",
        source_url="https://sam.gov/opp/abc123/view",
        external_id="abc123",
    )
    c = NormalizedOpportunity(
        source_id="contractor_boards",
        title="Other",
        buyer_name="Acme",
        source_url="https://remotive.com/remote-jobs/other",
        external_id="other-1",
    )
    assert a.dedupe_key == b.dedupe_key == opportunity_dedupe_key(
        source_id="sam_gov", external_id="abc123"
    )
    deduped = dedupe_opportunities([a, b, c])
    assert len(deduped) == 2
    assert {row.external_id for row in deduped} == {"abc123", "other-1"}


def test_run_global_discovery_slot_rotation_and_no_side_effects(monkeypatch) -> None:
    # Patch the shared httpx.Client once with a URL router. Patching
    # module.httpx.Client repeatedly would overwrite the same class object.
    def _handler(url, params=None, headers=None):
        url_s = str(url)
        if "remotive.com" in url_s:
            return _FakeResponse(payload={"jobs": []})
        if "worldbank.org" in url_s:
            return _FakeResponse(payload={"procnotices": []})
        if "osp.admin.mn.gov" in url_s:
            return _FakeResponse(status_code=503, text="down")
        return _FakeResponse(status_code=404, text="unexpected url")

    monkeypatch.setattr(
        "httpx.Client",
        lambda *a, **k: _FakeClient(handler=_handler),
    )

    slot0 = sources_for_slot(0)
    slot1 = sources_for_slot(1)
    assert slot0[0].source_id == "sam_gov"
    assert slot1[0].source_id == "mn_swift"

    result = run_global_discovery(
        slot_index=0,
        organization_id="org-test",
        query="administrative support",
        limit_per_source=5,
        source_ids=["sam_gov", "commercial_buyers", "contractor_boards"],
    )
    assert result["organization_id"] == "org-test"
    assert result["auto_submitted"] is False
    assert result["buyers_contacted"] is False
    assert result["invented_listings"] is False
    statuses = result["source_statuses"]
    assert statuses["sam_gov"]["status"] == SOURCE_AUTH_REQUIRED
    assert statuses["commercial_buyers"]["status"] == SOURCE_UNAVAILABLE
    assert statuses["contractor_boards"]["status"] == SOURCE_NO_RESULTS
    assert result["deduped_count"] == 0

    catalog = list_discovery_sources()
    assert {row["source_id"] for row in catalog} >= {
        "sam_gov",
        "mn_swift",
        "international",
        "commercial_buyers",
        "contractor_boards",
    }


def test_commercial_parser_rejects_directory_pages() -> None:
    directory = parse_commercial_rfp_item(
        {
            "id": "d1",
            "title": "About us — company directory",
            "company_name": "Acme Corp",
            "url": "https://example.com/about",
            "description": "Meet the team and corporate overview.",
        }
    )
    assert directory is None
    rfp = parse_commercial_rfp_item(
        {
            "id": "r1",
            "title": "Request for Proposal: CRM cleanup vendor",
            "buyer": "Acme Procurement",
            "url": "https://example.com/rfp/crm",
            "description": "Seeking vendors for CRM data cleanup. Statement of work attached.",
            "budget": "$12,000",
        }
    )
    assert rfp is not None
    assert rfp.qualification_flags["verified_purchasing_intent"] is True
    assert rfp.compensation_known is True
