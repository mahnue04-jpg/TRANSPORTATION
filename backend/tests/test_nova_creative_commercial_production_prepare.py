"""Prepare-only commercial production package tests.

No provider network, no Stripe LIVE, no publish side effects.
"""
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.core.nova.creative_studio.commercial_production_prepare import (
    DEFAULT_MAX_ONE_SHOT_COST_USD,
    PROPOSED_SELLABLE_OFFER_USD,
    nci_central_summary,
    prepare_commercial_production,
    quote_one_shot_cost,
    supervised_sellable_offer_metadata,
)


def _scene(index=1, visual_prompt="Two actors work beside a canoe", duration_seconds=5):
    return SimpleNamespace(
        index=index,
        visual_prompt=visual_prompt,
        description="",
        duration_seconds=duration_seconds,
    )


def _image(path, *, scene_index=1, asset_id="img-1"):
    return SimpleNamespace(
        id=asset_id,
        kind="image",
        status="GENERATED",
        url=str(path),
        metadata={"scene_index": scene_index},
    )


def _verified_adapter(checked="0.35", *, network=False, currency="USD", **extra):
    def adapter(cap: Decimal):
        assert cap == DEFAULT_MAX_ONE_SHOT_COST_USD or cap <= DEFAULT_MAX_ONE_SHOT_COST_USD
        payload = {
            "checked_cost_usd": checked,
            "currency": currency,
            "network_contacted": network,
            "unit": "second",
            "unit_price": "0.07",
            "endpoint_id": "fal-ai/kling-video/v1/standard/image-to-video",
        }
        payload.update(extra)
        return payload

    return adapter


def _prepare(tmp_path, *, scenes=None, assets=None, status="AVAILABLE", budget=True,
             max_cost_usd=1, quote_adapter=None, include_nci_summary=True, **kw):
    picture = tmp_path / "first-scene.png"
    if not picture.exists():
        picture.write_bytes(b"saved-image-fixture")
    return prepare_commercial_production(
        scenes=scenes if scenes is not None else [_scene()],
        assets=assets if assets is not None else [_image(picture)],
        provider_status=SimpleNamespace(status=status),
        budget_confirmed=budget,
        media_resolver=lambda url: url,
        max_cost_usd=max_cost_usd,
        quote_adapter=quote_adapter,
        include_nci_summary=include_nci_summary,
        **kw,
    )


def test_prepare_blocks_without_quote_adapter_and_never_networks(tmp_path):
    package = _prepare(tmp_path)
    assert package["mode"] == "PREPARE_ONLY"
    assert package["status"] == "BLOCKED"
    assert "QUOTE_ADAPTER_NOT_INJECTED" in package["blockers"]
    assert package["cost_quote"]["network_contacted"] is False
    assert package["cost_quote"]["verified"] is False
    assert package["generation_submitted"] is False
    assert package["provider_charge_incurred"] is False
    assert package["paid_provider_activation"] is False
    assert package["payment_activated"] is False
    assert package["stripe_live"] is False
    assert package["auto_publish"] is False
    assert package["published"] is False


def test_ready_package_requires_readiness_and_verified_quote(tmp_path):
    package = _prepare(tmp_path, quote_adapter=_verified_adapter())
    assert package["status"] == "READY_FOR_OWNER_REVIEW"
    assert package["blockers"] == []
    assert package["readiness"]["status"] == "READY_TO_REQUEST"
    assert package["readiness"]["reference_image_asset_id"] == "img-1"
    assert package["cost_quote"]["verified"] is True
    assert package["cost_quote"]["checked_cost_usd"] == "0.35"
    assert package["cost_quote"]["max_cost_usd"] == "1.00"
    assert package["cost_quote"]["within_cap"] is True
    assert package["cost_quote"]["provider_billing_guaranteed"] is False
    assert package["generation_submitted"] is False
    assert package["fal_submission_authorized"] is False
    assert package["customer_delivery_authorized"] is False


def test_readiness_blockers_propagate_even_with_verified_quote(tmp_path):
    package = _prepare(
        tmp_path,
        scenes=[],
        assets=[],
        status="DISABLED",
        budget=False,
        quote_adapter=_verified_adapter(),
    )
    assert package["status"] == "BLOCKED"
    assert set(package["blockers"]) >= {
        "STORYBOARD_REQUIRED",
        "VIDEO_PROVIDER_NOT_AVAILABLE",
        "BUDGET_CONFIRMATION_REQUIRED",
        "FIRST_SCENE_REFERENCE_IMAGE_REQUIRED",
    }
    assert package["paid_provider_activation"] is False


def test_quote_over_cap_or_invalid_cap_never_marks_ready(tmp_path):
    over = _prepare(tmp_path, quote_adapter=_verified_adapter(checked="1.01"))
    assert over["status"] == "BLOCKED"
    assert "QUOTE_EXCEEDS_COST_CAP" in over["blockers"]
    assert over["cost_quote"]["within_cap"] is False

    invalid = _prepare(tmp_path, max_cost_usd=None, quote_adapter=_verified_adapter())
    assert "INVALID_OR_MISSING_COST_CAP" in invalid["blockers"]
    assert invalid["generation_submitted"] is False


@pytest.mark.parametrize("limit", [0, -1, 1.01, "NaN", "Infinity", True])
def test_invalid_cost_caps_fail_closed_without_adapter_call(limit):
    called = []

    def adapter(cap):
        called.append(cap)
        return {"checked_cost_usd": "0.10", "currency": "USD"}

    quote = quote_one_shot_cost(max_cost_usd=limit, quote_adapter=adapter)
    assert quote["verified"] is False
    assert "INVALID_OR_MISSING_COST_CAP" in quote["blockers"]
    assert called == []
    assert quote["network_contacted"] is False


def test_adapter_failure_and_bad_currency_are_safe():
    def boom(_cap):
        raise RuntimeError("provider unreachable")

    failed = quote_one_shot_cost(max_cost_usd=1, quote_adapter=boom)
    assert failed["verified"] is False
    assert "QUOTE_ADAPTER_FAILED" in failed["blockers"]
    assert failed["network_contacted"] is False

    bad_currency = quote_one_shot_cost(
        max_cost_usd=0.5,
        quote_adapter=_verified_adapter(checked="0.20", currency="EUR"),
    )
    assert "QUOTE_CURRENCY_UNSUPPORTED" in bad_currency["blockers"]
    assert bad_currency["verified"] is False


def test_protected_playback_and_secure_download_gates_documented(tmp_path):
    package = _prepare(tmp_path, quote_adapter=_verified_adapter())
    playback = package["protected_playback"]
    downloads = package["secure_downloads"]
    assert playback["authenticated_owner_required"] is True
    assert playback["bearer_token_from_url_forbidden"] is True
    assert playback["cache_control"] == "private, no-store"
    assert playback["private_object_head_before_stream"] is True
    assert playback["ready"] is False
    assert downloads["checksum_required_for_private_objects"] is True
    assert downloads["cross_owner_denied"] is True
    assert downloads["query_token_forbidden"] is True
    assert downloads["publish_ready"] is False
    assert downloads["ready"] is False


def test_supervised_sellable_offer_stays_unpublished_draft():
    offer = supervised_sellable_offer_metadata()
    assert offer["proposed_customer_price_usd"] == f"{PROPOSED_SELLABLE_OFFER_USD:.2f}"
    assert offer["status"] == "OWNER_REVIEW_DRAFT"
    assert offer["auto_charge"] is False
    assert offer["auto_publish"] is False
    assert offer["listed_publicly"] is False
    assert offer["stripe_live"] is False
    assert offer["customer_visible"] is False
    assert offer["source_issue"] == 473


def test_nci_summary_is_read_only_and_unverified(tmp_path):
    package = _prepare(tmp_path, quote_adapter=_verified_adapter())
    summary = package["nci_summary"]
    assert summary["mode"] == "PREPARE_ONLY"
    assert summary["verification"] == "unverified"
    assert summary["generation_submitted"] is False
    assert summary["provider_charge_incurred"] is False
    assert summary["payment_activated"] is False
    assert summary["published"] is False
    assert summary["quote_verified"] is True
    assert summary["within_cost_cap"] is True

    omitted = _prepare(tmp_path, quote_adapter=_verified_adapter(), include_nci_summary=False)
    assert "nci_summary" not in omitted
    rebuilt = nci_central_summary(omitted)
    assert rebuilt["verification"] == "unverified"
    assert rebuilt["sellable_listed"] is False


def test_multi_scene_and_wrong_duration_remain_blocked(tmp_path):
    picture = tmp_path / "image.png"
    picture.write_bytes(b"fixture")
    multi = _prepare(
        tmp_path,
        scenes=[_scene(1), _scene(2)],
        assets=[_image(picture)],
        quote_adapter=_verified_adapter(),
    )
    assert "MULTI_SCENE_PROJECT_NOT_SINGLE_SHOT" in multi["blockers"]
    assert multi["status"] == "BLOCKED"

    long = _prepare(
        tmp_path,
        scenes=[_scene(duration_seconds=10)],
        assets=[_image(picture)],
        quote_adapter=_verified_adapter(),
    )
    assert "FIRST_SCENE_NOT_FIVE_SECONDS" in long["blockers"]


def test_exact_cap_boundary_accepted_for_quote_only():
    quote = quote_one_shot_cost(
        max_cost_usd="1.00",
        quote_adapter=_verified_adapter(checked="1.00"),
    )
    assert quote["verified"] is True
    assert quote["checked_cost_usd"] == "1.00"
    assert quote["provider_billing_guaranteed"] is False
