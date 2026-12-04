from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_procurement_summary import procurement_inbox_summary

NOW=datetime(2026,12,4,tzinfo=timezone.utc)
BASE={"identifier":"a"*32,"title":"Database analysis","issuer":"Fixture agency",
      "deadline_raw":"2026-12-20","last_seen":NOW.isoformat(),
      "status":"UNVERIFIED_DISCOVERY","capability_score":None,
      "submission_authorized":False,"fee_status":"unknown","eligibility_status":"unknown",
      "availability_status":"unknown","source_mode":"injected_fixture"}
class Inbox:
    def __init__(self,rows):self.rows=rows
    def recent(self,*,scope,limit):
        assert scope=="owner-scope"
        assert limit==20
        return self.rows
def report(rows):
    return procurement_inbox_summary(Inbox(rows),authorized_scope="owner-scope",now=NOW)
def test_source_separation_and_no_qualification():
    result=report([BASE,{**BASE,"identifier":"b"*32,"source_mode":"sam_public_api","source_url":"https://invalid.example"}])
    assert result["fixture_record_count"]==1
    assert result["api_record_count"]==1
    assert result["qualified_opportunity_count"]==0
    assert result["records"][1]["source_url"]=="https://sam.gov/opp/"+"b"*32+"/view"
    assert result["submission_authorized"] is False
    assert result["owner_authentication_performed"] is False
def test_empty_inbox():
    assert report([])["recent_record_count"]==0
@pytest.mark.parametrize("change",[
    {"identifier":"bad"},{"source_mode":"unknown"},{"status":"QUALIFIED"},
    {"capability_score":9},{"submission_authorized":True},{"fee_status":"verified"},
    {"eligibility_status":"verified"},{"availability_status":"verified"},
    {"title":""},{"issuer":"x"*301},{"last_seen":None},
])
def test_invalid_record(change):
    with pytest.raises(ValueError):report([{**BASE,**change}])
def test_duplicate_and_oversized_batches():
    for rows in ([BASE,BASE],[BASE]*21):
        with pytest.raises(ValueError):report(rows)
def test_invalid_scope_and_clock():
    for scope,now in (("",NOW),("owner-scope",NOW.replace(tzinfo=None))):
        with pytest.raises(ValueError):
            procurement_inbox_summary(Inbox([]),authorized_scope=scope,now=now)
