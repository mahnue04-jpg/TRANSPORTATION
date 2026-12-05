from datetime import datetime,timezone
import pytest
from app.core.nova.commerce_growth_scheduler import run_tick as actual_tick

def run_tick(*args, **kwargs):
    kwargs.setdefault('preflight', lambda env, *, reader: {'status':'PASS'})
    return actual_tick(*args, **kwargs)

NOW=datetime(2026,12,4,6,tzinfo=timezone.utc)
BASE={"APP_ENV":"staging","AMICOR_ENVIRONMENT":"staging",
      "NOVA_COMMERCE_GROWTH_WORKER_ENABLED":"true",
      "NOVA_COMMERCE_GROWTH_SCHEDULER_ENABLED":"true",
      "NOVA_COMMERCE_GROWTH_STORAGE":"postgres",
      "NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED":"true",
      "NOVA_COMMERCE_GROWTH_SAM_ENABLED":"true"}

@pytest.mark.parametrize("key",["APP_ENV","AMICOR_ENVIRONMENT","NOVA_COMMERCE_GROWTH_WORKER_ENABLED","NOVA_COMMERCE_GROWTH_SCHEDULER_ENABLED"])
def test_disabled(key):
    assert run_tick({**BASE,key:"false"},now=NOW,runner=lambda *a,**k:pytest.fail("unexpected execution"))["status"]=="DISABLED"

def test_storage_gate():
    assert run_tick({**BASE,"NOVA_COMMERCE_GROWTH_STORAGE":"sqlite"},now=NOW,runner=lambda *a,**k:pytest.fail("unexpected execution"))["status"]=="CONFIGURATION_REQUIRED"

def test_independent_jobs():
    calls=[]
    def runner(env,*,now):
        calls.append((env["NOVA_COMMERCE_GROWTH_JOB"],now))
        return {"status":"SUCCEEDED","secret":"must not appear"}
    result=run_tick(BASE,now=NOW,runner=runner)
    assert calls==[("website_audit",NOW),("sam_discovery",NOW)]
    assert result["status"]=="SUCCEEDED"
    assert result["scheduler_activation_verified"] is False
    assert result["spending_authorized"] is False
    assert "secret" not in str(result)

def test_failure_isolation():
    def runner(env,*,now):
        if env["NOVA_COMMERCE_GROWTH_JOB"]=="website_audit":
            raise RuntimeError("private")
        return {"status":"SUCCEEDED"}
    result=run_tick(BASE,now=NOW,runner=runner)
    assert result["status"]=="INCOMPLETE"
    assert result["jobs"]==[{"job":"website_audit","status":"FAILED"},{"job":"sam_discovery","status":"SUCCEEDED"}]
    assert "private" not in str(result)

def test_duplicate_success():
    assert run_tick(BASE,now=NOW,runner=lambda *a,**k:{"status":"DUPLICATE_SUPPRESSED"})["status"]=="SUCCEEDED"

def test_no_enabled_jobs():
    assert run_tick({**BASE,"NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED":"false","NOVA_COMMERCE_GROWTH_SAM_ENABLED":"false"},now=NOW)["status"]=="INCOMPLETE"

def test_unknown_status():
    assert run_tick(BASE,now=NOW,runner=lambda *a,**k:{"status":"unknown"})["status"]=="INCOMPLETE"

def test_naive_clock():
    with pytest.raises(ValueError):
        run_tick(BASE,now=NOW.replace(tzinfo=None))

@pytest.mark.parametrize("status",["BLOCKED","UNKNOWN",None])
def test_database_preflight_blocks_assignments(status):
    result=actual_tick(BASE,now=NOW,preflight=lambda env,reader:{"status":status},runner=lambda *a,**k:pytest.fail("unexpected execution"))
    assert result["status"]=="CONFIGURATION_REQUIRED"
    assert result["jobs"]==[]
    assert result["database_preflight"]=="BLOCKED"

def test_preflight_exception_sanitized():
    def fail(*args,**kwargs):raise RuntimeError("private credential")
    result=actual_tick(BASE,now=NOW,preflight=fail,runner=lambda *a,**k:pytest.fail("unexpected execution"))
    assert result["status"]=="CONFIGURATION_REQUIRED"
    assert "private credential" not in str(result)

def test_real_preflight_requires_configuration():
    result=actual_tick(BASE,now=NOW,runner=lambda *a,**k:pytest.fail("unexpected execution"))
    assert result["status"]=="CONFIGURATION_REQUIRED"

@pytest.mark.parametrize("hour,expected",[(0,True),(2,False),(4,False),(6,True),(8,False),(12,True),(18,True),(22,False)])
def test_search_review_cadence(hour,expected):
    calls=[]
    def runner(env,*,now):
        calls.append(env["NOVA_COMMERCE_GROWTH_JOB"])
        return {"status":"SUCCEEDED"}
    result=run_tick({**BASE,"NOVA_COMMERCE_GROWTH_SEARCH_REVIEW_ENABLED":"true"},now=NOW.replace(hour=hour),runner=runner)
    assert result["status"]=="SUCCEEDED"
    assert calls==["website_audit","sam_discovery"]+(["search_review"] if expected else [])

def test_search_only_preflight():
    env={**BASE,"NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED":"false","NOVA_COMMERCE_GROWTH_SAM_ENABLED":"false","NOVA_COMMERCE_GROWTH_SEARCH_REVIEW_ENABLED":"true"}
    result=actual_tick(env,now=NOW,preflight=lambda *a,**k:{"status":"BLOCKED"},runner=lambda *a,**k:pytest.fail("unexpected execution"))
    assert result["status"]=="CONFIGURATION_REQUIRED"

def test_search_failure_does_not_claim_success():
    def runner(env,*,now):
        return {"status":"CONFIGURATION_REQUIRED" if env["NOVA_COMMERCE_GROWTH_JOB"]=="search_review" else "SUCCEEDED"}
    result=run_tick({**BASE,"NOVA_COMMERCE_GROWTH_SEARCH_REVIEW_ENABLED":"true"},now=NOW,runner=runner)
    assert result["status"]=="INCOMPLETE"
    assert result["jobs"][-1]=={"job":"search_review","status":"CONFIGURATION_REQUIRED"}


@pytest.mark.parametrize("hour",[2,4,8,10,14,16,20,22])
def test_search_only_idle_tick(hour):
    env={**BASE,"NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED":"false","NOVA_COMMERCE_GROWTH_SAM_ENABLED":"false","NOVA_COMMERCE_GROWTH_SEARCH_REVIEW_ENABLED":"true"}
    result=run_tick(env,now=NOW.replace(hour=hour),runner=lambda *a,**k:pytest.fail("unexpected execution"))
    assert result["status"]=="NOT_DUE"
    assert result["jobs"]==[]
    assert result["scheduler_activation_verified"] is False

def test_idle_tick_does_not_bypass_database_gate():
    env={**BASE,"NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED":"false","NOVA_COMMERCE_GROWTH_SAM_ENABLED":"false","NOVA_COMMERCE_GROWTH_SEARCH_REVIEW_ENABLED":"true"}
    result=actual_tick(env,now=NOW.replace(hour=2),preflight=lambda *a,**k:{"status":"BLOCKED"},runner=lambda *a,**k:pytest.fail("unexpected execution"))
    assert result["status"]=="CONFIGURATION_REQUIRED"

@pytest.mark.parametrize("status,exit_code",[("NOT_DUE",0),("SUCCEEDED",0),("INCOMPLETE",1),("CONFIGURATION_REQUIRED",1),("DISABLED",1)])
def test_scheduler_exit_code(monkeypatch,capsys,status,exit_code):
    from app.core.nova import commerce_growth_scheduler as scheduler
    import json
    monkeypatch.setattr(scheduler,"run_tick",lambda env:{"status":status,"jobs":[]})
    assert scheduler.main()==exit_code
    assert json.loads(capsys.readouterr().out)["status"]==status
