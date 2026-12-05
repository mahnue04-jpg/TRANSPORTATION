from dataclasses import replace
from datetime import datetime,timezone,timedelta
import pytest
from app.core.nova.commerce_growth_search import SearchMetrics,prioritize_search_pages,search_page_review
NOW=datetime(2026,12,4,12,tzinfo=timezone.utc)
URL="https://getamicor.com/"
ROW=SearchMetrics(URL,1000,10,NOW)
def test_page_review():
    r=search_page_review(page_url=URL,status_code=200,html='<title>Nova</title><meta name="description" content="Services"><meta name="viewport" content="width=device-width"><link rel="canonical" href="/"><h1>Nova</h1><img alt="" src="decorative.png"><a href="/buy">Buy</a><a href="/buy#details">Details</a><a href="https://example.invalid/">External</a>',approved_purchase_urls=[URL+"buy"])
    assert r["issues"]==[]
    assert r["internal_link_count"]==1 and r["missing_alt_count"]==0
    assert not any(r[k] for k in ("search_index_verified","ranking_verified","page_changes_authorized","checkout_verified"))
def test_page_issues():
    r=search_page_review(page_url=URL,status_code=200,html='<h1>A</h1><h1>B</h1><img src="x"><meta name="robots" content="noindex">')
    assert {"REVIEW_PRIMARY_HEADING","MISSING_VIEWPORT","IMAGE_ALT_ATTRIBUTE_MISSING","NOINDEX"}<=set(r["issues"])
def test_priority():
    r=prioritize_search_pages([ROW,SearchMetrics(URL+"services",2000,30,NOW)],now=NOW)
    assert [x["impressions"] for x in r["candidates"]]==[2000,1000]
    assert r["candidates"][1]["ctr_bps"]==100
    assert not any(r[k] for k in ("search_provider_authenticated","ranking_verified","changes_authorized","revenue_verified"))
@pytest.mark.parametrize("row",[replace(ROW,impressions=99,clicks=0),replace(ROW,clicks=20),replace(ROW,clicks=1000)])
def test_no_candidate(row):
    assert prioritize_search_pages([row],now=NOW)["status"]=="NO_CANDIDATES"
@pytest.mark.parametrize("row",[replace(ROW,page_url="https://example.invalid/"),replace(ROW,page_url="https://getamicor.com:444/"),replace(ROW,page_url="https://user@getamicor.com/"),replace(ROW,clicks=1001),replace(ROW,clicks=-1),replace(ROW,impressions=True),replace(ROW,observed_at=NOW-timedelta(days=31)),replace(ROW,observed_at=NOW+timedelta(seconds=1)),replace(ROW,observed_at=NOW.replace(tzinfo=None))])
def test_invalid(row):
    with pytest.raises(ValueError):prioritize_search_pages([row],now=NOW)
def test_duplicates_and_conflicts():
    assert len(prioritize_search_pages([ROW,ROW],now=NOW)["candidates"])==1
    r=prioritize_search_pages([ROW,replace(ROW,clicks=11)],now=NOW)
    assert r["conflicting_page_count"]==1 and not r["candidates"]
def test_latest_observation():
    assert prioritize_search_pages([replace(ROW,observed_at=NOW-timedelta(days=1),clicks=50),ROW],now=NOW)["candidates"][0]["clicks"]==10
def test_limit():
    assert len(prioritize_search_pages([ROW,replace(ROW,page_url=URL+"services")],now=NOW,limit=1)["candidates"])==1
