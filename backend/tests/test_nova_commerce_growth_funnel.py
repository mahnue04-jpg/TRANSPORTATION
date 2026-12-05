from datetime import datetime,timezone,timedelta
from dataclasses import replace
import pytest
from app.core.nova.commerce_growth_funnel import FunnelEvent,funnel_summary,match_offer
NOW=datetime(2026,12,4,18,tzinfo=timezone.utc)
def event(n,stage,product=None,**kw):
    return replace(FunnelEvent(str(n),"session",stage,NOW-timedelta(minutes=10-n),"organic",True,product),**kw)
def test_complete_funnel():
    rows=[event(1,"visit"),event(2,"product_view","starter_task"),event(3,"inquiry","starter_task"),event(4,"checkout_start","starter_task")]
    result=funnel_summary(rows+rows,now=NOW)
    assert result["session_counts"]==dict(visit=1,product_view=1,inquiry=1,checkout_start=1)
    assert result["first_visit_sources"]["organic"]==1 and not result["revenue_verified"]
def test_no_consent():
    assert funnel_summary([event(1,"visit",consent=False)],now=NOW)["session_counts"]["visit"]==0
def test_no_visit():
    assert funnel_summary([event(2,"product_view","starter")],now=NOW)["session_counts"]["product_view"]==0
def test_cross_product():
    rows=[event(1,"visit"),event(2,"product_view","starter"),event(3,"inquiry","launch"),event(4,"checkout_start","starter")]
    assert funnel_summary(rows,now=NOW)["session_counts"]==dict(visit=1,product_view=1,inquiry=0,checkout_start=0)
def test_conflict():
    with pytest.raises(ValueError):funnel_summary([event(1,"visit"),event(1,"visit",source="social")],now=NOW)
@pytest.mark.parametrize("row",[event(1,"visit",source="invalid"),event(1,"visit",session_id="email@example.com"),event(1,"visit",observed_at=NOW+timedelta(seconds=1)),event(1,"payment","starter"),event(1,"visit",consent=1)])
def test_invalid(row):
    with pytest.raises(ValueError):funnel_summary([row],now=NOW)
@pytest.mark.parametrize("need,budget,recurring,expected",[("single_task",4900,False,"starter_task"),("starter_access",999,True,"starter"),("starter_access",999,False,"free_scope_check"),("ongoing_business",100,True,"free_scope_check"),("explore",0,False,"free_scope_check")])
def test_offer(need,budget,recurring,expected):
    r=match_offer(need=need,budget_minor=budget,recurring_accepted=recurring)
    assert r["recommendation"]==expected and not r["purchase_authorized"]
