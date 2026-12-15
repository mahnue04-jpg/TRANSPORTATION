import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.nova.creative_studio.creative_ops_report import (
    get_creative_ops_report,
    store_creative_ops_report,
)


def test_concurrent_tenants_preserved(tmp_path, monkeypatch):
    path = tmp_path / "ops.json"
    monkeypatch.setenv("NOVA_CREATIVE_OPS_REPORT_PATH", str(path))
    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda i: store_creative_ops_report(f"org-{i}", {"count": i}), range(32)))
    for i in range(32):
        assert get_creative_ops_report(f"org-{i}")["report"] == {"count": i}


@pytest.mark.parametrize("original", [b"{broken", b"[]", b'{"org-a":{"report":null}}'])
def test_invalid_snapshot_not_overwritten(tmp_path, monkeypatch, original):
    path = tmp_path / "ops.json"
    path.write_bytes(original)
    monkeypatch.setenv("NOVA_CREATIVE_OPS_REPORT_PATH", str(path))
    with pytest.raises(OSError):
        store_creative_ops_report("org-b", {"count": 1})
    assert path.read_bytes() == original


def test_legacy_snapshot_preserved(tmp_path, monkeypatch):
    path = tmp_path / "ops.json"
    path.write_text(json.dumps({"organization_id": "org-a", "report": {"count": 3}}))
    monkeypatch.setenv("NOVA_CREATIVE_OPS_REPORT_PATH", str(path))
    store_creative_ops_report("org-b", {"count": 4})
    assert get_creative_ops_report("org-a")["report"] == {"count": 3}
    assert get_creative_ops_report("org-b")["report"] == {"count": 4}
