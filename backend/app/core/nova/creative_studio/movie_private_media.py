"""Private on-disk Movie Studio assets; no direct HTTP file route.

Only the project-owned asset-file endpoint may return these files. The logical
URL is a storage key, not a public playback URL. Keep files outside all static
roots, including the local development fallback and the Render media mount.
"""
from __future__ import annotations

import re
from pathlib import Path

from starlette.responses import Response
from starlette.staticfiles import StaticFiles

PRIVATE_MOVIE_PREFIX = "/private/nova-creative/movie-media"
_FILE_NAME = re.compile(r"^(?:imp|val)_[0-9a-f]{12}\.(?:png|jpg|jpeg|webp|wav|mp3|m4a|mp4)$", re.I)
_LEGACY_NAME = re.compile(
    r"(?:-(?:character|environment|voice|soundtrack|sfx)-imp_[0-9a-f]{12}\.(?:png|jpg|jpeg|webp|wav|mp3|m4a)"
    r"|-movie-studio-validation-val_[0-9a-f]{12}\.mp4)$", re.I
)


def private_movie_root(public_root: Path, *, static_root: Path | None = None) -> Path:
    """Choose a non-public sibling directory on the existing media disk."""
    public = public_root.resolve()
    static = (static_root or Path(__file__).resolve().parents[4] / "static").resolve()
    if public == static or static in public.parents:
        candidate = static.parent / ".nova-creative-private-movies"
    else:
        candidate = public.with_name(public.name + "-private-movies")
    # No configured or symlinked directory may redirect private bytes into a
    # public tree. Refuse overlap in either direction.
    if candidate.is_symlink():
        raise OSError("Private Movie Studio storage cannot be a symlink.")
    resolved = candidate.resolve()
    for mounted in (public, static):
        if resolved == mounted or mounted in resolved.parents or resolved in mounted.parents:
            raise OSError("Private Movie Studio storage overlaps a public media directory.")
    return resolved


def is_private_movie_url(url: str | None) -> bool:
    return str(url or "").startswith(PRIVATE_MOVIE_PREFIX + "/")


def private_movie_path(public_root: Path, url: str | None) -> Path | None:
    if not is_private_movie_url(url):
        return None
    name = str(url)[len(PRIVATE_MOVIE_PREFIX) + 1:]
    if not _FILE_NAME.fullmatch(name):
        return None
    root = private_movie_root(public_root)
    path = root / name
    if path.is_symlink():
        return None
    return path


def is_private_movie_filename(url: str | None) -> bool:
    name = str(url or "").rsplit("/", 1)[-1]
    return bool(_LEGACY_NAME.search(name) or _FILE_NAME.fullmatch(name))


def is_movie_private_asset(asset) -> bool:
    metadata = asset.metadata or {}
    return bool(
        metadata.get("movie_studio_import")
        or metadata.get("movie_studio_validation")
        or is_private_movie_url(asset.url)
        or is_private_movie_filename(asset.url)
    )


class MoviePrivacyStaticFiles(StaticFiles):
    """Deny legacy Movie Studio files even via /static and /assets aliases.

    Newly imported files never enter these trees. Legacy records can still be
    retrieved by the signed-in owner using the existing asset-file endpoint.
    """

    async def get_response(self, path: str, scope) -> Response:
        name = Path(path).name
        if _LEGACY_NAME.search(name) or _FILE_NAME.fullmatch(name):
            return Response(status_code=404, headers={"Cache-Control": "private, no-store"})
        return await super().get_response(path, scope)
