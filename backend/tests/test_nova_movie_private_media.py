"""Local no-provider privacy tests using synthetic bytes only."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.testclient import TestClient

from app.core.nova.creative_studio.movie_private_media import (
    PRIVATE_MOVIE_PREFIX, MoviePrivacyStaticFiles, is_movie_private_asset,
    private_movie_path, private_movie_root,
)


class MoviePrivacyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.static = self.base / "static"
        self.public = self.static / "generated" / "nova-creative"
        self.public.mkdir(parents=True)
        self.private = private_movie_root(self.public, static_root=self.static)
        self.private.mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def test_private_root_outside_static_and_public(self):
        self.assertNotIn(self.static, self.private.parents)
        self.assertNotIn(self.public, self.private.parents)
        self.assertEqual(self.private.parent, self.base)
        disk_media = self.base / "data" / "nova_creative"
        durable = private_movie_root(disk_media, static_root=self.static)
        self.assertEqual(durable.parent, disk_media.parent)

    def test_private_url_rejects_traversal_and_symlink(self):
        disk = self.base / "data" / "public"
        disk.mkdir(parents=True)
        private = private_movie_root(disk)
        private.mkdir()
        valid = PRIVATE_MOVIE_PREFIX + "/imp_a123456789ab.png"
        self.assertEqual(private_movie_path(disk, valid), private / "imp_a123456789ab.png")
        for bad in ("/../outside.png", "/x/imp_a123456789ab.png", "/%2e%2e/imp_a123456789ab.png",
                    "/imp_a123456789ab.png?token=abc", "/imp_a123456789ab.exe"):
            self.assertIsNone(private_movie_path(disk, PRIVATE_MOVIE_PREFIX + bad))
        (private / "imp_a123456789ab.png").symlink_to(self.public / "ordinary.png")
        self.assertIsNone(private_movie_path(disk, valid))

    def test_private_root_symlink_to_public_fails_closed(self):
        self.private.rmdir()
        self.private.symlink_to(self.public, target_is_directory=True)
        with self.assertRaises(OSError):
            private_movie_root(self.public, static_root=self.static)

    def test_all_public_aliases_deny_legacy_files_and_new_files(self):
        legacy = [
            "owner-cproj_123456789abc-character-imp_123456789abc.png",
            "owner-cproj_123456789abc-environment-imp_123456789abc.jpg",
            "owner-cproj_123456789abc-voice-imp_123456789abc.wav",
            "owner-cproj_123456789abc-soundtrack-imp_123456789abc.mp3",
            "owner-cproj_123456789abc-sfx-imp_123456789abc.m4a",
            "cproj_123456789abc-movie-studio-validation-val_123456789abc.mp4",
        ]
        for name in legacy:
            (self.public / name).write_bytes(b"synthetic-private")
        (self.public / "ordinary.png").write_bytes(b"unrelated-public")
        (self.private / "imp_123456789abc.png").write_bytes(b"new-private")
        # Defense in depth: a misplaced private filename still cannot be served.
        (self.public / "imp_123456789abc.png").write_bytes(b"misplaced-private")
        app = Starlette(routes=[
            Mount("/static", MoviePrivacyStaticFiles(directory=self.static)),
            Mount("/assets", MoviePrivacyStaticFiles(directory=self.static)),
            Mount("/media/nova-creative", MoviePrivacyStaticFiles(directory=self.public)),
        ])
        with TestClient(app) as client:
            for prefix in ("/static/generated/nova-creative/", "/assets/generated/nova-creative/", "/media/nova-creative/"):
                self.assertEqual(client.get(prefix + "ordinary.png").content, b"unrelated-public")
                for name in legacy:
                    self.assertEqual(client.get(prefix + name).status_code, 404)
                    self.assertEqual(client.head(prefix + name).status_code, 404)
                    self.assertEqual(client.get(prefix + name, headers={"Range": "bytes=0-1"}).status_code, 404)
                self.assertEqual(client.get(prefix + "imp_123456789abc.png").status_code, 404)
            self.assertEqual(client.get(PRIVATE_MOVIE_PREFIX + "/imp_123456789abc.png").status_code, 404)

    def test_private_asset_classification_and_legacy_detection(self):
        self.assertTrue(is_movie_private_asset(SimpleNamespace(metadata={"movie_studio_import": True}, url="/ordinary.png")))
        self.assertTrue(is_movie_private_asset(SimpleNamespace(metadata={"movie_studio_validation": True}, url="/ordinary.mp4")))
        self.assertTrue(is_movie_private_asset(SimpleNamespace(metadata={}, url=PRIVATE_MOVIE_PREFIX + "/imp_123456789abc.png")))
        self.assertTrue(is_movie_private_asset(SimpleNamespace(metadata={}, url="/media/nova-creative/owner-cproj_123456789abc-voice-imp_123456789abc.wav")))
        self.assertFalse(is_movie_private_asset(SimpleNamespace(metadata={}, url="/media/nova-creative/ordinary.mp4")))


if __name__ == "__main__":
    unittest.main()
