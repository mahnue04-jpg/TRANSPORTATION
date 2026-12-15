"""Concurrent service-level Snap tests against a disposable CI PostgreSQL container.

Never point these tests at a hosted or customer database.
"""
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.auth import UserContext
from app.core.nova.snap import service
from app.core.nova.snap.models import SnapMessage, SnapSignal
from app.db.session import Base
from app.db.models import User as PlatformUser

_CI_URL = "postgresql+psycopg2://snapci:snapci@127.0.0.1:5432/snapci"


@pytest.fixture
def pg_sessions(monkeypatch):
    if os.getenv("SNAP_CI_POSTGRES_URL") != _CI_URL or os.getenv("GITHUB_ACTIONS") != "true":
        pytest.skip("requires the isolated GitHub Actions Snap PostgreSQL container")
    engine = create_engine(_CI_URL, pool_size=8, max_overflow=0, connect_args={"options": "-c statement_timeout=10000 -c lock_timeout=5000"})
    tables = [table for table in Base.metadata.sorted_tables if table.name.startswith("nova_snap_")]
    assert tables
    tables = [PlatformUser.__table__, *tables]
    Base.metadata.create_all(engine, tables=tables)
    service.reset_limits()
    monkeypatch.setattr(service, "_seq_indexes_ready", False)
    sessions = sessionmaker(bind=engine, autoflush=False)
    try:
        with sessions() as db:
            for uid in ("owner", "peer"):
                db.add(PlatformUser(id=uid, email=f"{uid}@example.invalid", hashed_password="not-a-login-hash", display_name=uid, organization_id="snap-ci-org", role="dispatcher"))
            db.commit()
            service._ensure_seq_indexes(db)
        yield sessions
    finally:
        service.reset_limits()
        Base.metadata.drop_all(engine, tables=tables)
        engine.dispose()


def _user(uid, org="snap-ci-org"):
    return UserContext(user_id=uid, email=f"{uid}@example.invalid", role="dispatcher", organization_id=org)


def _conversation(sessions):
    owner, peer = _user("owner"), _user("peer")
    with sessions() as db:
        pending = service.request_contact(db, owner, peer.user_id)
        service.respond_contact(db, peer, pending["contact_id"], True)
        cid = service.create_direct(db, owner, peer.user_id)["conversation_id"]
    return owner, peer, cid


def _parallel(fn, count=4):
    barrier = Barrier(count, timeout=15)
    def run(i):
        barrier.wait()
        return fn(i)
    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(run, range(count)))


def test_postgres_concurrent_messages_preserve_order_and_retry_identity(pg_sessions):
    owner, peer, cid = _conversation(pg_sessions)
    def send(i):
        with pg_sessions() as db:
            return service.post_message(db, owner, cid, f"Concurrent message {i}", f"msg-concurrent-{i}")
    results = _parallel(send)
    assert len({row["message_id"] for row in results}) == 4
    with pg_sessions() as db:
        rows = db.query(SnapMessage).filter_by(conversation_id=cid).order_by(SnapMessage.seq).all()
        assert [row.seq for row in rows] == [1, 2, 3, 4]
        fetched = service.list_messages(db, peer, cid, after_seq=2)
        assert [row["seq"] for row in fetched] == [3, 4]
    def duplicate(i):
        with pg_sessions() as db:
            return service.post_message(db, owner, cid, "Retry same request", "message-same-retry")
    retries = _parallel(duplicate, 2)
    assert len({row["message_id"] for row in retries}) == 1
    assert sum(row.get("duplicate", False) for row in retries) == 1
    with pg_sessions() as db:
        assert db.query(SnapMessage).filter_by(conversation_id=cid).count() == 5
        with pytest.raises(HTTPException) as err:
            service.list_messages(db, _user("outsider", "other-org"), cid)
        assert getattr(err.value, "status_code", None) == 404


def test_postgres_concurrent_call_signals_have_unique_order(pg_sessions):
    owner, peer, cid = _conversation(pg_sessions)
    with pg_sessions() as db:
        call_id = service.start_call(db, owner, cid, "audio")["call_id"]
        service.accept_call(db, peer, call_id)
    def signal(i):
        with pg_sessions() as db:
            actor = owner if i % 2 == 0 else peer
            return service.post_signal(db, actor, call_id, kind="quality", payload="good", client_signal_id=f"signal-concurrent-{i}")
    results = _parallel(signal)
    assert sorted(row["seq"] for row in results) == [1, 2, 3, 4]
    def duplicate(i):
        with pg_sessions() as db:
            return service.post_signal(db, owner, call_id, kind="quality", payload="good", client_signal_id="signal-same-retry")
    retries = _parallel(duplicate, 2)
    assert len({row["signal_id"] for row in retries}) == 1
    assert sum(row["duplicate"] for row in retries) == 1
    with pg_sessions() as db:
        rows = db.query(SnapSignal).filter_by(call_id=call_id).order_by(SnapSignal.seq).all()
        assert [row.seq for row in rows] == [1, 2, 3, 4, 5]


def test_postgres_missing_optional_label_table_does_not_poison_transaction(pg_sessions):
    from sqlalchemy import text
    with pg_sessions() as db:
        db.execute(text("DROP TABLE platform_users"))
        db.commit()
        assert service._label(db, "owner") == "Member"
        assert db.execute(text("SELECT 1")).scalar_one() == 1
