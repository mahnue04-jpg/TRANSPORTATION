"""Director V2 UI is additive and hidden by default. Legacy controls stay."""

from __future__ import annotations

from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "static/nova-creative/index.html").read_text(encoding="utf-8")
JS = (ROOT / "static/nova-creative/director-v2.js").read_text(encoding="utf-8")
CSS = (ROOT / "static/nova-creative/creative.css").read_text(encoding="utf-8")
CREATIVE_JS = (ROOT / "static/nova-creative/creative.js").read_text(encoding="utf-8")

BASELINE_IDS = {
    "studio-main",
    "project-create-btn",
    "movie-studio",
    "movie-produce",
    "start-talking-cartoon",
    "start-animated-movie",
    "start-original-soundtrack",
    "start-music-video",
    "build-walking-commercial-15s",
    "build-walking-commercial-30s",
    "build-walking-commercial-60s",
    "build-final-promo",
    "director-import-json",
    "import-growth-plan",
    "workspace-title",
    "asset-list",
    "cartoon-character",
    "interactive-player",
}


def test_seven_workspaces_and_baseline_controls_remain():
    for name in ("dashboard", "movie", "commercial", "music", "image", "media", "production"):
        assert f'data-workspace-link="{name}"' in HTML
    ids = set(re.findall(r'\bid="([^"]+)"', HTML))
    missing = BASELINE_IDS - ids
    assert not missing, missing
    assert "Six-character forest friends" in HTML
    assert "Make talking cartoon" in HTML
    assert ids >= BASELINE_IDS
    assert len(ids) >= 257


def test_director_panel_is_present_but_hidden_by_default():
    assert 'id="director-v2-panel"' in HTML
    assert "hidden" in HTML.split('id="director-v2-panel"', 1)[1].split(">", 1)[0]
    assert "Start a project" in HTML
    assert "Guided (default)" in HTML
    assert "AI Creative Director" in HTML
    assert "director-v2.js" in HTML
    assert "CREATIVE_DIRECTOR_V2" not in CREATIVE_JS  # existing creative.js not rewritten as the director
    assert "/api/nova/creative/director/v2/status" in JS
    assert 'id="director-v2-artifacts"' in HTML
    assert "/artifacts/" in JS
    assert "downloadArtifact" in JS
    assert "setTimeout" in JS and "revokeObjectURL" in JS
    assert "link.click();\n    link.remove();\n    URL.revokeObjectURL" not in JS
    assert "Not live model intelligence" in HTML
    assert "Live AI BLOCKED" in HTML
    assert 'id="director-v2-back"' in HTML
    assert 'id="director-v2-retry"' in HTML
    assert 'id="director-v2-cancel"' in HTML
    assert 'id="director-v2-next-action"' in HTML
    assert "amicor:session-recovered" in JS
    assert "amicor:session-invalid" in JS
    assert "AbortController" in JS
    assert "requestGeneration" in JS
    assert "__stale" in JS
    assert "AmiCorDirectorV2" in JS
    assert "AmiCorDirectorV2" in CREATIVE_JS
    assert "studioOwnerDenied" in CREATIVE_JS
    assert "position: sticky;\n  bottom: 0;" not in CSS
    assert "Download your private file" in JS
    assert 'runAction("export_deliverable"' in JS
    assert '/actions/" + encodeURIComponent(action)' in JS
    assert "/sessions/\" + encodeURIComponent(sessionId) + \"/message" in JS or "/message" in JS
    assert "/messages" not in JS
    assert "/onboarding" in JS
    assert "/approve" in JS
    assert "No project selected. Create or select one from Dashboard." not in CREATIVE_JS
    assert "setupSpeech" in JS
    assert "inFlightCount" in JS
    assert "chooseCategory" in JS
    assert "fileArtifactName" in JS
    assert "replaceVideoPlayer" in JS
    assert "busy || inFlightCount > 0" in JS or "inFlightCount > 0" in JS
    assert "authFetch" in JS
    assert "data-director-files" in JS
    assert "That would restart the plan" in JS
    assert 'reason === "forced_refresh"' in JS
    assert 'stage === "rendering" && state.status === "in_progress"' in JS
    assert "60 * 1000" not in JS
    assert "SpeechRecognition" in JS
    assert "res.status === 401" in JS
    assert "position:sticky;top:0;z-index:50" not in CSS.replace(" ", "")
    assert 'id="director-v2-library"' in HTML
    assert 'id="director-v2-library-form"' in HTML
    assert 'id="director-v2-quality"' in HTML
    assert "/library" in JS
    assert "uploadLibrary" in JS
    assert "FormData" in JS
    assert "quality_class" in JS
    assert "assign_media" in JS
    assert "revise_scene" in JS
    assert "Edit this scene" in JS
    assert "full_length" in JS
    assert 'category === "movie"' in JS
    assert "pendingFullLength" in JS
    assert "payload.full_length = true" in JS
    assert "movieFullLengthPayload" in JS
    assert "Continue or Retry retries it" in JS
    assert "is still requested" in JS
    assert 'if (pendingFullLength) return runAction("export_deliverable", movieFullLengthPayload())' in JS
    assert 'pendingFullLength || (state && (state.status === "failed"' in JS
    assert "state.pending_full_length" in JS
    assert 'state.category === "movie" && state.pending_full_length' in JS
    assert "action_result.full_length === true" in JS
    assert "inFlightCount = 0" in JS
    assert "if (isCurrent(generation)) {\n        inFlightCount = Math.max(0, inFlightCount - 1)" in JS
    assert 'return runAction("back", {})' in JS
    assert JS.count("bumpGeneration();") >= 2
    assert 'action !== "export_deliverable") pendingFullLength = false' in JS
    assert 'action === "cancel" || action === "pause" || action === "back" || action === "start_local_preview"' in JS
    assert 'return runAction("export_deliverable", {})' in JS
    assert "action_result.full_length === true" in JS
    assert "restoreProductionComposer" not in JS
    assert "Object.assign({}, payload, { full_length: true })" not in JS
    assert 'movieInput.value = ""' in JS
    assert '$("director-v2-input").value = ""' in JS
    assert "Type a scene heading" in JS
    assert "payload.dialogue = draft.slice" not in JS


def test_director_js_does_not_call_paid_providers():
    low = JS.lower()
    assert "openai" not in low
    assert "fal.ai" not in low
    assert "stripe" not in low
    assert "magical forest" not in low
    assert "mahyen" not in low
