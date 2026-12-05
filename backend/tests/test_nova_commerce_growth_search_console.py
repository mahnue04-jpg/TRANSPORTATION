from datetime import datetime,timezone
import pytest
from app.core.nova.commerce_growth_search_console import review_search_console
NOW=datetime(2026,12,4,12,tzinfo=timezone.utc)
def test_provider_fixture():
    def fetch(token,body):
        assert token=="fixture"
        assert body["dimensions"]==["page"] and body["dataState"]=="final"
        assert body["startDate"]=="2026-11-03" and body["endDate"]=="2026-11-30"
        return {"rows":[{"keys":["https://getamicor.com/"],"impressions":1000.0,"clicks":10.0}]}
    r=review_search_console(now=NOW,token="fixture",enabled=True,fetcher=fetch)
    assert r["status"]=="OBSERVED" and r["review_status"]=="OWNER_REVIEW"
    assert r["candidates"][0]["ctr_bps"]==100
    assert r["source_mode"]=="injected_fixture"
    assert not any(r[k] for k in ("search_provider_authenticated","coverage_complete","changes_authorized","revenue_verified"))
def test_disabled():
    assert review_search_console(now=NOW)["status"]=="DISABLED"
@pytest.mark.parametrize("token",["","bad token","\n","x"*8193])
def test_token(token):
    assert review_search_console(now=NOW,token=token,enabled=True)["status"]=="CONFIGURATION_REQUIRED"
@pytest.mark.parametrize("row",[
    {"keys":["https://other.invalid/"],"impressions":100,"clicks":1},
    {"keys":["https://getamicor.com/"],"impressions":100,"clicks":101},
    {"keys":["https://getamicor.com/"],"impressions":True,"clicks":0},
    {"keys":["https://getamicor.com/"],"impressions":100.5,"clicks":1},
    {"keys":[],"impressions":100,"clicks":1},
    {"keys":["https://getamicor.com:444/"],"impressions":100,"clicks":1}])
def test_invalid(row):
    assert review_search_console(now=NOW,token="fixture",enabled=True,fetcher=lambda *_:{"rows":[row]})["status"]=="FETCH_OR_PARSE_FAILED"
def test_empty():
    r=review_search_console(now=NOW,token="fixture",enabled=True,fetcher=lambda *_:{})
    assert r["status"]=="OBSERVED" and r["observation_count"]==0 and r["review_status"]=="NO_CANDIDATES"
def test_failure():
    def fail(*args):raise OSError("private detail")
    assert review_search_console(now=NOW,token="fixture",enabled=True,fetcher=fail)=={"status":"FETCH_OR_PARSE_FAILED","changes_authorized":False}
