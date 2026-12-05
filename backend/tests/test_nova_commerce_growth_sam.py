from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_sam import discover_sam

NOW=datetime(2026,12,4,6,tzinfo=timezone.utc)
NOTICE={"noticeId":"a"*32,"title":"Database analysis","fullParentPathName":"Fixture agency","responseDeadLine":"2026-12-20T12:00:00-05:00"}

def test_disabled():
    assert discover_sam(now=NOW,fetcher=lambda _:pytest.fail("unexpected request"))["status"]=="DISABLED"

def test_missing_key():
    assert discover_sam(now=NOW,enabled=True)["status"]=="CONFIGURATION_REQUIRED"

def test_discovery_deduplicates_and_does_not_qualify():
    calls=[]
    def fetch(params):
        calls.append(params)
        return {"opportunitiesData":[NOTICE],"totalRecords":2}
    result=discover_sam(now=NOW,enabled=True,api_key="fixture",fetcher=fetch)
    assert result["status"]=="OBSERVED"
    assert len(calls)==3
    assert {p["ncode"] for p in calls}=={"541511","541512","541910"}
    assert len(result["notices"])==1
    assert result["truncated"] is True
    assert result["qualified_count"]==0
    assert result["notices"][0]["capability_score"] is None
    assert result["live_discovery_performed"] is False
    assert result["submission_authorized"] is False
    assert "fixture" not in str(result).lower().replace("injected_fixture","").replace("fixture agency","")

def test_invalid_notice_excluded():
    result=discover_sam(now=NOW,enabled=True,api_key="key",fetcher=lambda _:{"opportunitiesData":[{**NOTICE,"noticeId":"invalid"}],"totalRecords":1})
    assert result["notices"]==[]

def test_source_failure_sanitized():
    def fetch(_):
        raise RuntimeError("secret credential")
    result=discover_sam(now=NOW,enabled=True,api_key="secret",fetcher=fetch)
    assert result["status"]=="SOURCE_FAILED"
    assert "secret" not in str(result)
    assert result["notices"]==[]

def test_empty_is_not_qualified():
    result=discover_sam(now=NOW,enabled=True,api_key="key",fetcher=lambda _:{"opportunitiesData":[],"totalRecords":0})
    assert result["status"]=="OBSERVED"
    assert result["qualified_count"]==0

@pytest.mark.parametrize("limit",[0,101,True])
def test_bad_limits(limit):
    with pytest.raises(ValueError):
        discover_sam(now=NOW,enabled=True,api_key="key",limit=limit)
