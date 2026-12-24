"""Owner-preview playback for iPhone and Safari. No public media URLs."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.nova.creative_studio.models import CreativeAsset
from app.core.nova.creative_studio.router import webhook_router
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.store import CreativeStudioStore
from app.db.session import get_db

ROOT = Path(__file__).resolve().parents[1]


def _encode_mp4(path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("ffmpeg is required to build a playable mp4")
    encoded = subprocess.run(
        [
            ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=black:s=160x120:d=1",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
            "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-movflags", "+faststart", str(path),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if encoded.returncode != 0 or not path.is_file():
        pytest.skip("ffmpeg could not encode a playable H.264/AAC file")


def _preview_client(monkeypatch, service) -> TestClient:
    studio_router = __import__("app.core.nova.creative_studio.router", fromlist=["get_service"])
    monkeypatch.setattr(studio_router, "get_service", lambda db=None: service)
    app = FastAPI()
    app.include_router(webhook_router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required to build a playable mp4")
def test_owner_preview_is_inline_ranged_video_and_download_is_attachment(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "unit-test-preview-secret")
    media = tmp_path / "media"
    media.mkdir()
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_DIR", str(media))
    monkeypatch.setenv("NOVA_CREATIVE_MEDIA_PUBLIC_PREFIX", "/media/nova-creative")
    mp4 = media / "clip.mp4"
    _encode_mp4(mp4)

    service = CreativeStudioService(CreativeStudioStore())
    project = service.create_project(
        "owner-a",
        {"title": "Owner preview playback", "project_type": "short_video", "platform": "TikTok", "duration_target": 30},
    )
    asset = CreativeAsset(
        id="asset-preview-1",
        project_id=project["id"],
        owner_id="owner-a",
        kind="video",
        title="Owner review clip",
        content="preview",
        status="GENERATED",
        url="/media/nova-creative/clip.mp4",
        metadata={},
    )
    service.store.save_asset(asset)

    detail = service.get_project("owner-a", project["id"])
    saved = next(row for row in detail["assets"] if row["id"] == asset.id)
    assert saved["media_available"] is True
    assert saved["playback_url"].startswith("/api/nova/creative/owner-preview/")
    assert saved["download_url"] == saved["playback_url"] + "?download=1"
    assert saved["url"] == "/media/nova-creative/clip.mp4"

    client = _preview_client(monkeypatch, service)
    played = client.get(saved["playback_url"])
    assert played.status_code == 200, played.text
    assert played.headers["content-type"].startswith("video/mp4")
    assert played.headers["content-disposition"].lower().startswith("inline")
    assert "attachment" not in played.headers["content-disposition"].lower()
    assert played.headers["accept-ranges"] == "bytes"
    assert played.headers["cache-control"] == "private, no-store"
    assert played.headers["x-amicor-preview"] == "owner-only"
    assert b"ftyp" in played.content[:64]

    ranged = client.get(saved["playback_url"], headers={"Range": "bytes=0-31"})
    assert ranged.status_code == 206, ranged.text
    assert ranged.headers["content-type"].startswith("video/mp4")
    assert ranged.headers["content-range"].startswith("bytes 0-31/")
    assert ranged.headers["accept-ranges"] == "bytes"
    assert ranged.content == played.content[:32]

    downloaded = client.get(saved["download_url"])
    assert downloaded.status_code == 200, downloaded.text
    assert downloaded.headers["content-type"].startswith("video/mp4")
    assert "attachment" in downloaded.headers["content-disposition"].lower()
    assert downloaded.content == played.content

    rejected = client.get("/api/nova/creative/owner-preview/not-a-token")
    assert rejected.status_code == 403

    head = client.head(saved["playback_url"])
    assert head.status_code == 200
    assert head.headers["content-type"].startswith("video/mp4")
    assert head.headers["accept-ranges"] == "bytes"


def test_creative_ui_plays_owner_preview_urls() -> None:
    js = (ROOT / "static" / "nova-creative" / "creative.js").read_text(encoding="utf-8")
    assert "function mediaPlaybackUrl(row)" in js
    assert "row.playback_url" in js
    assert "escapeHtml(playUrl)" in js
    assert "<video controls playsinline" in js
    assert "download_url" in js
    assert "asset-auth-download" in js
    assert "/media/nova-creative/" in js
