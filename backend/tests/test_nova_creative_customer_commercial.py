"""Customer script storyboard and pronunciation helpers. No paid providers."""

from __future__ import annotations

from app.core.nova.creative_studio.customer_commercial import (
    products_from_script,
    spoken_brand,
    storyboard_from_customer_script,
)
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore


SCRIPT = "\n".join(
    [
        "AMICOR helps owners see the work clearly.",
        "VoiceLedger Pro Personal keeps daily books in order.",
        "VoiceLedger Pro Business tracks company reserves.",
        "Growth Agent drafts the next campaign for review.",
        "Operations Agent prepares tasks before anything moves.",
        "Work and Revenue lists opportunities to review.",
        "Creative Studio plans the customer video.",
        "Visit getamicor.com to explore AMICOR.",
    ]
)


def test_storyboard_uses_customer_script_and_brief():
    service = CreativeStudioService(CreativeStudioStore())
    project = service.create_project(
        "owner-customer",
        {"title": "Customer commercial", "project_type": "short_video", "platform": "TikTok", "duration_target": 30},
    )
    service.create_brief(
        "owner-customer",
        {
            "project_id": project["id"],
            "topic": "Six AMICOR products for independent owners",
            "cta": "Visit getamicor.com.",
            "audience": "independent owners",
        },
    )
    service._save_text_asset(
        owner_id="owner-customer",
        project_id=project["id"],
        kind="presenter_script",
        title="Talking presenter script",
        content=SCRIPT,
        status="GENERATED",
    )
    board = service.generate_storyboard("owner-customer", project["id"])
    voiceovers = [scene["voiceover_text"] for scene in board["scenes"]]
    assert voiceovers[0] == "AMICOR helps owners see the work clearly."
    assert "VoiceLedger Pro Personal keeps daily books in order." in voiceovers
    assert "Creative Studio plans the customer video." in voiceovers
    assert board["script_source"] == "customer_script"
    assert "Six AMICOR products" in board["scenes"][0]["description"]
    assert all("AMICOR Nova" not in line for line in voiceovers)
    scripts = [asset for asset in service.store.list_assets(project["id"], "owner-customer") if asset.kind == "script"]
    assert scripts == []
    from app.core.nova.creative_studio.customer_commercial import production_lines

    lined = "Meet AMICOR\nVoiceLedger Pro Personal keeps books. It also tracks mileage."
    rows = production_lines(lined)
    assert [row["text"] for row in rows] == [
        "Meet AMICOR",
        "VoiceLedger Pro Personal keeps books. It also tracks mileage.",
    ]


def test_generated_script_does_not_replace_brief_storyboard():
    service = CreativeStudioService(CreativeStudioStore())
    project = service.create_project(
        "owner-customer",
        {"title": "Brief only", "project_type": "short_video", "platform": "TikTok", "duration_target": 30},
    )
    service.create_brief(
        "owner-customer",
        {"project_id": project["id"], "topic": "inventory reconciliation", "cta": "Visit getamicor.com."},
    )
    service.generate_script("owner-customer", project["id"])
    board = service.generate_storyboard("owner-customer", project["id"])
    assert board["script_source"] == "generated_brief"
    assert any(asset.kind == "script" for asset in service.store.list_assets(project["id"], "owner-customer"))


def test_pronunciation_and_six_products():
    assert spoken_brand("Visit getamicor.com to explore AMICOR.") == "Visit get AH-mih-kor dot com to explore AH-mih-kor."
    assert products_from_script(SCRIPT) == [
        "personal",
        "business",
        "growth",
        "operations",
        "work",
        "studio",
    ]
    board = storyboard_from_customer_script(
        SCRIPT,
        brief_topic="Six AMICOR products",
        brief_cta="Visit getamicor.com.",
        duration_seconds=30,
        audience="owners",
    )
    assert board["scenes"][-1]["visual_prompt"].startswith("Closing scene")
