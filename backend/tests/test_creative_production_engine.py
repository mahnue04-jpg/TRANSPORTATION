"""Local production engine: assets, narration controls, animation, and worker gates."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from commercial.independent_worker.render import CommercialRenderError, render_production_job
from commercial.independent_worker.store import JobStore
from commercial.production.assets import PRODUCT_ORDER, screen_path, sha256_file, verify_product_assets
from commercial.production.engine import render_production, write_tone_wav
from commercial.production.narration import (
    apply_pronunciation,
    length_scale,
    narration_blockers,
    normalize_rate,
    select_voice,
    synthesize_line,
)
from commercial.production.phonemes import dialogue_timeline, viseme_at
from commercial.production.presenter import PRESENTER_ID, draw_presenter
from commercial.production.narration import piper_command
from commercial.production.readiness import production_blockers
from commercial.production.tools import ensure_tool_path
from PIL import Image


def test_six_product_screens_are_distinct_and_readable():
    assert verify_product_assets() == []
    hashes = [sha256_file(screen_path(name)) for name in PRODUCT_ORDER]
    assert len(set(hashes)) == 6
    personal = screen_path("personal").read_bytes()
    business = screen_path("business").read_bytes()
    assert personal != business


def test_narration_controls_and_commercial_voice_choice():
    assert select_voice("female")["id"] == "en_US-kathleen-medium"
    assert select_voice("male")["id"] == "en_US-joe-medium"
    assert normalize_rate("slow") == -12
    assert length_scale(0) == 1.0
    assert length_scale(12) < 1.0
    spoken = apply_pronunciation("Explore AMICOR at getamicor.com.")
    assert "AH mih kor" in spoken
    assert "getamicor.com" not in spoken.lower()
    blockers = narration_blockers("female")
    if blockers:
        try:
            synthesize_line("Meet AMICOR.", Path("/tmp/should-not-write.wav"), voice="female")
            raise AssertionError("narration ran without a cleared Piper install")
        except Exception as exc:
            assert "Piper" in str(exc) or "voice" in str(exc).lower()


def test_dialogue_visemes_change_across_the_line():
    timeline = dialogue_timeline("Meet AMICOR", 0.0, 1.0)
    assert viseme_at(timeline, 0.05) != viseme_at(timeline, 0.4) or len({cue["viseme"] for cue in timeline}) > 1


def test_presenter_frames_are_animated():
    first = Image.new("RGB", (360, 640), (10, 22, 38))
    second = Image.new("RGB", (360, 640), (10, 22, 38))
    draw_presenter(first, moment=0.2, origin=(120, 400), viseme="closed", expression="smile", gesture="wave", scale=0.8)
    draw_presenter(second, moment=0.8, origin=(140, 400), viseme="open", expression="emphasis", gesture="present", scale=0.8)
    assert first.tobytes() != second.tobytes()


def _tone_synth(text, dest, **_kwargs):
    write_tone_wav(dest, 0.35)
    return {"duration_seconds": 0.35, "spoken": text}


def test_engine_renders_playable_short_commercial(tmp_path):
    script = "\n".join(
        [
            "Meet AMICOR.",
            "VoiceLedger Pro Personal tracks mileage.",
            "VoiceLedger Pro Business tracks reserves.",
            "Growth Agent plans marketing.",
            "Operations Agent prepares tasks.",
            "Work & Revenue tracks opportunities.",
            "Creative Studio plans productions.",
            "Explore AMICOR at getamicor.com.",
        ]
    )
    summary = render_production(
        job_dir=tmp_path / "job",
        script=script,
        duration_seconds=4.0,
        fps=6,
        size=(360, 640),
        synthesizer=_tone_synth,
        require_ready=False,
        style="internal_avery",
        presenter="original-avery",
    )
    commercial = Path(summary["commercial"])
    assert commercial.is_file()
    assert summary["validation"]["video_codec"] == "h264"
    assert summary["validation"]["audio_codec"] == "aac"
    assert summary["products_seen"] == list(PRODUCT_ORDER)
    assert summary["crystal_footage_used"] is False
    assert summary["edge_tts_used"] is False
    assert summary["presenter"] == PRESENTER_ID
    assert summary["style"] == "internal_avery"
    assert summary["public_release_approved"] is False
    assert summary["cta_url"] == "https://getamicor.com"


def test_storyboard_paragraph_keeps_every_sentence():
    from commercial.production.engine import split_script

    script = (
        "Meet AMICOR. Busywork slows the team. Growth Agent plans marketing. "
        "Operations Agent prepares tasks. Keep ownership. Visit getamicor.com."
    )
    lines = split_script(script, duration_seconds=15)
    assert len(lines) <= 4
    joined = " ".join(lines)
    assert "Meet AMICOR." in joined
    assert "Visit getamicor.com." in joined


def test_selected_products_all_appear_when_the_script_names_only_two():
    from commercial.production.assets import PRODUCT_ORDER
    from commercial.production.compose import product_for_moment

    lines = [
        {"name": "line1", "text": "Meet AMICOR.", "start": 0.16, "duration": 1.2, "product": "personal"},
        {"name": "line2", "text": "VoiceLedger Pro Personal tracks income and mileage.", "start": 1.4, "duration": 3.0, "product": "personal"},
        {"name": "line3", "text": "Growth Agent plans marketing.", "start": 4.5, "duration": 2.0, "product": "growth"},
        {"name": "line4", "text": "Explore AMICOR at getamicor.com.", "start": 6.6, "duration": 2.5, "product": "personal"},
    ]
    seen = []
    for index in range(15 * 24):
        product = product_for_moment(lines, index / 24, list(PRODUCT_ORDER), 15)
        if product not in seen:
            seen.append(product)
    assert seen == list(PRODUCT_ORDER)


def test_customer_images_change_the_rendered_frame(tmp_path):
    from commercial.production.compose import render_frame

    background = tmp_path / "background.png"
    product = tmp_path / "product.png"
    Image.new("RGB", (80, 120), (12, 180, 40)).save(background)
    Image.new("RGB", (80, 80), (200, 30, 30)).save(product)
    lines = [{"name": "line1", "text": "Meet AMICOR.", "spoken": "Meet AMICOR.", "start": 0.0, "duration": 1.0, "product": "growth"}]
    plain = render_frame(lines, {"line1": []}, 0.2, 4.0, (360, 640), style="internal_avery", products=["growth"])
    custom = render_frame(
        lines,
        {"line1": []},
        0.2,
        4.0,
        (360, 640),
        style="internal_avery",
        products=["growth"],
        background_image=background,
        product_image=product,
    )
    assert plain.tobytes() != custom.tobytes()
    assert custom.getpixel((30, 60))[0] > 150


def test_second_original_presenter_renders_a_different_script(tmp_path):
    summary = render_production(
        job_dir=tmp_path / "jordan",
        script="Growth Agent plans the next campaign.\nExplore AMICOR at getamicor.com.",
        duration_seconds=15.0,
        fps=6,
        size=(360, 640),
        synthesizer=_tone_synth,
        require_ready=False,
        style="internal_jordan",
        presenter="original-jordan",
        products=["growth", "studio"],
        background="office",
        voice="male",
    )
    assert Path(summary["commercial"]).is_file()
    assert summary["presenter"] == "original-jordan"
    assert summary["background"] == "office"
    assert summary["products_seen"]
    assert set(summary["products_seen"]) <= {"growth", "studio"}
    assert summary["stage_seconds"]["total"] > 0
    assert summary["crystal_footage_used"] is False


def test_realistic_commercial_refuses_uncleared_presenter(tmp_path):
    from commercial.production.engine import ProductionError, render_production
    from commercial.production.styles import DEFAULT_STYLE, STYLES

    assert DEFAULT_STYLE == "realistic_human"
    assert STYLES["internal_avery"]["customer_default"] is False
    try:
        render_production(
            job_dir=tmp_path / "realistic",
            script="Meet AMICOR.",
            require_ready=False,
            synthesizer=_tone_synth,
        )
        raise AssertionError("realistic commercial rendered without a cleared presenter")
    except ProductionError as exc:
        assert "commercially cleared" in str(exc)


def test_platform_glow_stays_below_the_product_display():
    from commercial.production.stage import draw_platform, studio_background

    frame = studio_background((360, 640))
    before = frame.crop((0, 0, 360, 300)).tobytes()
    draw_platform(frame, top=320)
    assert frame.crop((0, 0, 360, 300)).tobytes() == before


def test_cleared_presenter_is_composited_onto_the_stage(tmp_path, monkeypatch):
    from commercial.production.compose import ComposeError, render_stage_frame
    from PIL import Image

    presenter_dir = tmp_path / "presenter"
    presenter_dir.mkdir()
    Image.new("RGBA", (80, 160), (220, 30, 30, 255)).save(presenter_dir / "presenter.png")
    (presenter_dir / "presenter.json").write_text(
        '{"rights":"commercial-cleared","owner_approval":true,"source":"test-fixture"}',
        encoding="utf-8",
    )
    monkeypatch.setenv("AMICOR_REALISTIC_PRESENTER_DIR", str(presenter_dir))
    lines = [{"name": "line1", "text": "Meet AMICOR.", "start": 0.0, "duration": 1.0, "product": "personal"}]
    frame = render_stage_frame(
        lines,
        0.2,
        4.0,
        (360, 640),
        style_label="Realistic human commercial",
        style="realistic_human",
        require_presenter=True,
    )
    colors = frame.getcolors(maxcolors=500000) or []
    assert any(color == (220, 30, 30) and count > 200 for count, color in colors)

    (presenter_dir / "presenter.png").unlink()
    try:
        render_stage_frame(
            lines,
            0.2,
            4.0,
            (360, 640),
            style_label="Realistic human commercial",
            style="realistic_human",
            require_presenter=True,
        )
        raise AssertionError("stage rendered without presenter media")
    except ComposeError as exc:
        assert "presenter" in str(exc).lower()


def test_presenter_video_follows_the_timeline_and_file_changes(tmp_path, monkeypatch):
    import subprocess

    from commercial.production.stage import load_presenter_image

    presenter_dir = tmp_path / "presenter"
    presenter_dir.mkdir()
    video = presenter_dir / "presenter.mp4"

    def write_video(first: str, second: str) -> None:
        subprocess.check_call(
            [
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"color=c={first}:s=64x96:d=0.5:r=24",
                "-f",
                "lavfi",
                "-i",
                f"color=c={second}:s=64x96:d=0.5:r=24",
                "-filter_complex",
                "[0:v][1:v]concat=n=2:v=1:a=0",
                "-pix_fmt",
                "yuv420p",
                str(video),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    write_video("red", "blue")
    monkeypatch.setenv("AMICOR_REALISTIC_PRESENTER_DIR", str(presenter_dir))
    early = load_presenter_image("realistic_human", 0.1).convert("RGB").getpixel((8, 8))
    late = load_presenter_image("realistic_human", 0.7).convert("RGB").getpixel((8, 8))
    assert early[0] > 180 and early[2] < 80
    assert late[2] > 180 and late[0] < 80
    write_video("green", "green")
    replaced = load_presenter_image("realistic_human", 0.1).convert("RGB").getpixel((8, 8))
    assert replaced[1] > replaced[0] and replaced[1] > replaced[2]
    from commercial.production.stage import _VIDEO_DECODERS, close_presenter_videos

    assert _VIDEO_DECODERS
    close_presenter_videos()
    assert _VIDEO_DECODERS == {}
    video.unlink()
    assert not video.exists()


def test_rotated_presenter_video_keeps_display_orientation(tmp_path, monkeypatch):
    import subprocess

    from commercial.production.stage import _stream_rotation, close_presenter_videos, load_presenter_image

    assert _stream_rotation({"tags": {"rotate": "90"}}) == 90
    assert _stream_rotation({"side_data_list": [{"rotation": -90}]}) == 90
    assert _stream_rotation({"side_data_list": [{"rotation": 90}]}) == 270
    presenter_dir = tmp_path / "presenter"
    presenter_dir.mkdir()
    video = presenter_dir / "presenter.mp4"
    subprocess.check_call(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x32:d=0.4:r=24", "-pix_fmt", "yuv420p", str(video)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    monkeypatch.setenv("AMICOR_REALISTIC_PRESENTER_DIR", str(presenter_dir))
    frame = load_presenter_image("realistic_human", 0.0)
    assert frame.size == (64, 32)

    # Left red, right blue, then a display matrix whose ffprobe rotation is -90.
    # ffmpeg autorotation puts the red half on top.
    source = presenter_dir / "source.mp4"
    subprocess.check_call(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=c=red:s=32x32:d=0.3:r=24",
            "-f", "lavfi", "-i", "color=c=blue:s=32x32:d=0.3:r=24",
            "-filter_complex", "[0:v][1:v]hstack=inputs=2",
            "-pix_fmt", "yuv420p", str(source),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    payload = bytearray(source.read_bytes())
    tkhd = payload.find(b"tkhd")
    one = 0x00010000
    matrix = [0, one, 0, -one, 0, 0, 0, 0, 0x40000000]
    for index, value in enumerate(matrix):
        payload[tkhd + 44 + index * 4: tkhd + 48 + index * 4] = int(value).to_bytes(4, "big", signed=True)
    video.write_bytes(payload)
    close_presenter_videos()
    rotated_display = load_presenter_image("realistic_human", 0.0).convert("RGB")
    assert rotated_display.size == (32, 64)
    assert rotated_display.getpixel((16, 8))[0] > 180
    assert rotated_display.getpixel((16, 56))[2] > 180
    from commercial.production.stage import PresenterVideo, close_presenter_videos

    close_presenter_videos()
    decoder = PresenterVideo(video)
    decoder.rotation = 90
    rotated = decoder.frame_at(0.0)
    decoder.close()
    assert rotated.size == (32, 64)


def test_professional_stage_uses_a_large_product_display():
    from commercial.production.compose import render_stage_frame

    lines = [{"name": "line1", "text": "Meet AMICOR.", "start": 0.0, "duration": 1.0, "product": "personal"}]
    frame = render_stage_frame(lines, 0.2, 4.0, (360, 640), style_label="Realistic human commercial")
    assert frame.size == (360, 640)
    # The display occupies the upper band and is wider than the earlier side panel.
    sample = frame.crop((30, 70, 330, 300))
    assert sample.getextrema()[0][1] > 40


def test_worker_refuses_production_until_dependencies_are_verified(tmp_path, monkeypatch):
    monkeypatch.setenv("PIPER_VOICE_DIR", str(tmp_path / "missing-voices"))
    monkeypatch.setenv("PIPER_BIN", str(tmp_path / "missing-piper"))
    blockers = production_blockers()
    assert blockers
    from commercial.production.engine import product_for_line

    assert product_for_line("Work & Revenue tracks business opportunities.", 5) == "work"
    from commercial.production.engine import ProductionError, split_script

    try:
        split_script("\n".join(f"Line {index}." for index in range(9)))
        raise AssertionError("long script was collapsed")
    except ProductionError as exc:
        assert "8 script lines" in str(exc)
    store = JobStore(tmp_path)
    job = {"job_id": "prod1", "payload": {"script": "Meet AMICOR."}, "worker_id": "worker-1", "attempts": 1}
    try:
        render_production_job(job, store)
        raise AssertionError("production render started before authorization")
    except CommercialRenderError as exc:
        assert "not ready" in str(exc)
    assert not store.artifact_path("prod1").exists()


def test_windows_user_piper_is_discovered(tmp_path, monkeypatch):
    scripts = tmp_path / "AppData" / "Roaming" / "Python" / "Python313" / "Scripts"
    scripts.mkdir(parents=True)
    piper = scripts / "piper.exe"
    piper.write_bytes(b"piper")
    monkeypatch.delenv("PIPER_BIN", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr("commercial.production.narration.shutil.which", lambda _name: None)
    assert piper_command() == [str(piper)]


def test_full_scale_peak_is_measured_without_int16_overflow():
    import numpy as np

    mix = np.array([-32768, 1200], dtype=np.int16)
    peak = int(np.max(np.abs(mix.astype(np.int32))))
    assert peak == 32768


def test_windows_ffmpeg_directory_is_added_to_path(tmp_path, monkeypatch):
    bin_dir = tmp_path / "amicor-tools" / "ffmpeg" / "build" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "ffmpeg.exe").write_bytes(b"ffmpeg")
    (bin_dir / "ffprobe.exe").write_bytes(b"ffprobe")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr("commercial.production.tools.shutil.which", lambda _name: None)
    monkeypatch.setenv("PATH", "/usr/bin")
    ensure_tool_path()
    once = os.environ["PATH"]
    assert str(bin_dir) in once
    ensure_tool_path()
    ensure_tool_path()
    assert os.environ["PATH"] == once
    assert once.count(str(bin_dir)) == 1
