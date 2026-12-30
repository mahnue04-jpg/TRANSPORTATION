"""Fail-closed isolated review runtime for Creative Director V2 HTTP.

Director HTTP must never open the hosted Creative Studio Session, SessionLocal,
object storage, or NOVA_CREATIVE_MEDIA_DIR. Review uses a local SQLite file and
temp roots under an explicit isolated directory, with fictional principals only.
"""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.nova.creative_studio.director_protect import (
    IsolatedReviewError,
    ProtectedProjectError,
    assert_isolated_storage,
    assert_not_protected,
)
from app.core.nova.creative_studio.schema_ensure import ensure_nova_creative_schema
from app.core.nova.creative_studio.service import CreativeStudioService
from app.core.nova.creative_studio.store import DbCreativeStudioStore

_TRUE = {"1", "true", "yes", "on"}
_ENGINE_GUARD = threading.Lock()
_ENGINE: Engine | None = None
_ENGINE_PATH: str | None = None
_SESSION_FACTORY: sessionmaker | None = None


@dataclass(frozen=True)
class IsolatedReviewPaths:
    root: Path
    sqlite: Path
    media: Path
    sessions: Path


def isolated_review_enabled() -> bool:
    return str(os.getenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW") or "").strip().lower() in _TRUE


def isolated_review_configured() -> bool:
    try:
        require_isolated_review()
        return True
    except (IsolatedReviewError, ProtectedProjectError, OSError, ValueError):
        return False


def _sqlite_file_from_database_url(raw: str) -> Path | None:
    value = str(raw or "").strip()
    if not value.lower().startswith("sqlite"):
        return None
    try:
        from sqlalchemy.engine.url import make_url

        parsed = make_url(value)
    except Exception:
        return None
    database = str(parsed.database or "").strip()
    if not database or database == ":memory:":
        return None
    return Path(database).expanduser().resolve()


def _must_live_under(path: Path, root: Path, *, label: str) -> Path:
    resolved = path.expanduser().resolve()
    root_resolved = root.expanduser().resolve()
    if resolved != root_resolved and not resolved.is_relative_to(root_resolved):
        raise ProtectedProjectError(
            "SHARED_STORAGE_REFUSED",
            f"Director {label} must stay under the isolated review root.",
        )
    return resolved


def require_isolated_review() -> IsolatedReviewPaths:
    """Refuse missing or unsafe isolated review configuration. Never default to hosted paths."""
    if not isolated_review_enabled():
        raise IsolatedReviewError(
            "ISOLATED_REVIEW_REQUIRED",
            (
                "Director V2 HTTP requires explicit isolated review mode "
                "(NOVA_CREATIVE_DIRECTOR_ISOLATED_REVIEW=true) with a dedicated local "
                "SQLite file and temp roots. The hosted Studio database is not used."
            ),
            http_status=409,
        )
    configured = str(os.getenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT") or "").strip()
    if not configured:
        raise IsolatedReviewError(
            "ISOLATED_REVIEW_REQUIRED",
            "NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT must be set to a local fictional review directory.",
            http_status=409,
        )
    root = assert_isolated_storage(Path(configured))
    if root == Path("/") or len(root.parts) < 3:
        raise IsolatedReviewError(
            "ISOLATED_REVIEW_REQUIRED",
            "Isolated review root is too broad. Use a dedicated subdirectory.",
            http_status=409,
        )

    sqlite_raw = str(os.getenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_SQLITE") or "").strip()
    sqlite = Path(sqlite_raw) if sqlite_raw else root / "fictional-studio.sqlite"
    sqlite = _must_live_under(assert_isolated_storage(sqlite), root, label="SQLite")
    if sqlite.suffix.lower() not in {".sqlite", ".db", ".sqlite3"}:
        raise IsolatedReviewError(
            "ISOLATED_REVIEW_REQUIRED",
            "Isolated review SQLite path must be a local .sqlite/.db file under the review root.",
            http_status=409,
        )

    media_raw = str(os.getenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_MEDIA") or "").strip()
    media = Path(media_raw) if media_raw else root / "media"
    media = _must_live_under(assert_isolated_storage(media), root, label="media")

    sessions = _must_live_under(root / "sessions", root, label="sessions")

    db_file = _sqlite_file_from_database_url(str(os.getenv("DATABASE_URL") or ""))
    extra_forbidden = [db_file] if db_file is not None else []
    assert_isolated_storage(sqlite, extra_forbidden=extra_forbidden)
    assert_isolated_storage(media, extra_forbidden=extra_forbidden)
    if db_file is not None and sqlite == db_file:
        raise ProtectedProjectError(
            "SHARED_STORAGE_REFUSED",
            "Isolated review SQLite must not be the application DATABASE_URL.",
        )
    return IsolatedReviewPaths(root=root, sqlite=sqlite, media=media, sessions=sessions)


def isolated_session_root() -> Path:
    """Session JSON root. HTTP review uses the validated tree; unit tests may use the temp fallback."""
    if isolated_review_enabled():
        return require_isolated_review().sessions
    configured = str(os.getenv("NOVA_CREATIVE_DIRECTOR_ISOLATED_ROOT") or "").strip()
    if configured:
        root = Path(configured)
    else:
        root = Path(os.getenv("TMPDIR") or "/tmp") / "amicor-director-v2-isolated"
    return assert_isolated_storage(root)


def isolated_media_root() -> Path:
    if isolated_review_enabled():
        return require_isolated_review().media
    return isolated_session_root()


def _isolated_engine(paths: IsolatedReviewPaths) -> tuple[Engine, sessionmaker]:
    global _ENGINE, _ENGINE_PATH, _SESSION_FACTORY
    sqlite_key = str(paths.sqlite)
    with _ENGINE_GUARD:
        if _ENGINE is not None and _ENGINE_PATH == sqlite_key and _SESSION_FACTORY is not None:
            return _ENGINE, _SESSION_FACTORY
        if _ENGINE is not None:
            _ENGINE.dispose()
        paths.sqlite.parent.mkdir(parents=True, exist_ok=True)
        paths.media.mkdir(parents=True, exist_ok=True)
        paths.sessions.mkdir(parents=True, exist_ok=True)
        engine = create_engine(
            f"sqlite:///{paths.sqlite}",
            connect_args={"check_same_thread": False},
            future=True,
        )
        url = str(engine.url)
        if not url.startswith("sqlite:"):
            engine.dispose()
            raise ProtectedProjectError(
                "SHARED_STORAGE_REFUSED",
                "Isolated review may only open a local SQLite file, never a hosted database.",
            )
        from app.db.session import engine as hosted_engine

        if engine is hosted_engine:
            engine.dispose()
            raise ProtectedProjectError(
                "SHARED_STORAGE_REFUSED",
                "Isolated review refused the shared application engine.",
            )
        ensure_nova_creative_schema(engine)
        factory = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
        _ENGINE = engine
        _ENGINE_PATH = sqlite_key
        _SESSION_FACTORY = factory
        return engine, factory


def isolated_studio_service(paths: IsolatedReviewPaths | None = None) -> CreativeStudioService:
    """CreativeStudioService bound to the fictional SQLite file. Never SessionLocal/get_service."""
    review = paths or require_isolated_review()
    _engine, factory = _isolated_engine(review)
    session: Session = factory()
    return CreativeStudioService(DbCreativeStudioStore(session))


def close_isolated_studio_service(service: CreativeStudioService | None) -> None:
    db = getattr(getattr(service, "store", None), "db", None)
    if db is None:
        return
    try:
        db.close()
    except Exception:
        pass


@contextmanager
def isolated_director() -> Iterator[Any]:
    from app.core.nova.creative_studio.director import CreativeDirector

    paths = require_isolated_review()
    service = isolated_studio_service(paths)
    try:
        yield CreativeDirector(studio_service=service)
    finally:
        close_isolated_studio_service(service)


def refuse_protected_reference_before_lookup(
    *,
    project_id: str | None = None,
    title: str | None = None,
    metadata: dict[str, Any] | None = None,
    extra_text: str | None = None,
    operation: str = "director_action",
) -> None:
    """Reject Magical Forest / configured protected IDs before any Studio store read."""
    assert_not_protected(
        project_id=project_id,
        title=title,
        metadata=metadata,
        extra_text=extra_text,
        operation=operation,
    )


def reset_isolated_runtime_for_tests() -> None:
    global _ENGINE, _ENGINE_PATH, _SESSION_FACTORY
    with _ENGINE_GUARD:
        if _ENGINE is not None:
            _ENGINE.dispose()
        _ENGINE = None
        _ENGINE_PATH = None
        _SESSION_FACTORY = None
