from dataclasses import replace
from datetime import datetime,timezone,timedelta
import pytest
from app.core.nova.commerce_growth_advisory import RetentionWindow,review_retention,commercial_advisory
from app.core.nova.commerce_growth_experiments import ExperimentArm
from app.core.nova.commerce_growth_launch_review import SupplierEvidence
from app.core.nova.commerce_growth_market import MarketObservation
from app.core.nova.commerce_growth_workflow import ProductCandidate
from app.core.nova.commerce_growth_economics import OpportunityEconomics

NOW=datetime(2026,12,4,12,tzinfo=timezone.utc)
W=RetentionWindow(100,2,100000,2000,1000,5000)
def retention(**changes):
    args=dict(window=W,currency="USD",started_at=NOW-timedelta(days=30),ended_at=NOW,now=NOW)
    args.update(changes)
    return review_retention(**args)
def test_retention_math():
    r=retention()
    assert r["customer_churn_bps"]==200
    assert r["gross_revenue_retention_bps"]==9700
    assert r["net_revenue_retention_bps"]==10200
    assert r["status"]=="OWNER_REVIEW" and r["risk_signal"] is False
    assert not any(r[k] for k in ("billing_authentication_performed","customer_contact_authorized","discount_authorized"))
@pytest.mark.parametrize("changes",[{"lost_customers":5},{"lost_mrr_minor":6000}])
def test_risk(changes):
    assert retention(window=replace(W,**changes))["risk_signal"] is True
@pytest.mark.parametrize("changes",[{"starting_customers":10},{"starting_mrr_minor":0,"lost_mrr_minor":0,"contraction_minor":0}])
def test_insufficient(changes):
    r=retention(window=replace(W,**changes))
    assert r["status"]=="INSUFFICIENT_EVIDENCE" and r["risk_signal"] is None
@pytest.mark.parametrize("changes",[{"lost_customers":101},{"lost_mrr_minor":100001},{"expansion_minor":-1},{"starting_customers":True}])
def test_invalid(changes):
    with pytest.raises(ValueError):retention(window=replace(W,**changes))
def test_wrong_period():
    assert "REQUIRE_30_DAY_WINDOW" in retention(started_at=NOW-timedelta(days=7))["reasons"]
def test_stale():
    with pytest.raises(ValueError):retention(started_at=NOW-timedelta(days=61),ended_at=NOW-timedelta(days=31))
def inputs():
    return dict(launch_inputs=dict(product_id="p1",product=ProductCandidate("Synthetic item","https://example.invalid/item","Synthetic demand","USD",3000,1000,200,100,True),
        observations=[MarketObservation("p1",s,"https://example.invalid/market",NOW,"USD",p,"Synthetic demand",True) for s,p in (("A",2500),("B",3000),("C",3500))],
        supplier=SupplierEvidence("Synthetic supplier","https://example.invalid/supply",NOW,"USD",1000,5,14,True,True,True,True),
        economics=OpportunityEconomics("USD",3000,1000,200,200,100,100,10000,True),now=NOW,maximum_order=10,maximum_lead_days=30),
        experiment_inputs=dict(control=ExperimentArm("control",300,20,10000,3000),variant=ExperimentArm("variant",300,30,15000,4000),currency="USD",started_at=NOW-timedelta(days=8),ended_at=NOW,now=NOW),
        retention_inputs=dict(window=W,currency="USD",started_at=NOW-timedelta(days=30),ended_at=NOW,now=NOW))
def test_advisory():
    r=commercial_advisory(**inputs())
    assert r["status"]=="OWNER_REVIEW"
    assert r["prioritized_actions"]==["PREPARE_OWNER_REVIEWED_COMMERCIAL_PLAN"]
    assert not any(r[k] for k in ("source_authentication_performed","revenue_verified","external_action_authorized","spending_authorized","customer_contact_authorized","production_ready"))
def test_risk_priority():
    a=inputs()
    a["retention_inputs"]["window"]=replace(W,lost_customers=10)
    a["launch_inputs"]["observations"]=[]
    a["experiment_inputs"]["variant"]=ExperimentArm("variant",100,5,1000,2000)
    r=commercial_advisory(**a)
    assert r["status"]=="HOLD"
    assert r["prioritized_actions"]==["REVIEW_CUSTOMER_RETENTION_RISK","RESOLVE_PRODUCT_LAUNCH_GAPS","CONTINUE_CONTROLLED_EXPERIMENT"]
def test_currency_mismatch():
    a=inputs()
    a["retention_inputs"]["currency"]="EUR"
    with pytest.raises(ValueError):commercial_advisory(**a)


def test_commercial_worker_persists_scoped_execution(tmp_path):
    from app.core.nova.commerce_growth_worker import run_once
    from app.core.nova.commerce_growth_ledger import ExecutionLedger
    from app.core.nova.commerce_growth_readonly import owner_scope
    from app.core.nova.commerce_growth_central import central_growth_summary
    path=tmp_path/"commercial.sqlite"
    ledger=ExecutionLedger(path)
    env={"APP_ENV":"staging","AMICOR_ENVIRONMENT":"staging",
         "NOVA_COMMERCE_GROWTH_WORKER_ENABLED":"true",
         "NOVA_COMMERCE_GROWTH_JOB":"product_review",
         "NOVA_COMMERCE_GROWTH_COMMERCIAL_REVIEW_ENABLED":"true",
         "NOVA_COMMERCE_GROWTH_OWNER_ORG":"synthetic-org",
         "NOVA_COMMERCE_GROWTH_OWNER_USER_ID":"synthetic-owner",
         "NOVA_COMMERCE_GROWTH_LEDGER":str(path)}
    assert run_once(env,now=NOW)["status"]=="CONFIGURATION_REQUIRED"
    result=run_once(env,now=NOW,supplied_commercial=[inputs()])
    assert result["status"]=="SUCCEEDED"
    assert result["counts"]=={"observed":1,"qualified":0,"held":1,"errors":0}
    assert result["reports"][0]["status"]=="OWNER_REVIEW"
    assert result["spending_authorized"] is False
    duplicate=run_once(env,now=NOW,supplied_commercial=[inputs()])
    assert duplicate["status"]=="DUPLICATE_SUPPRESSED"
    assert duplicate["reports"]==[]
    scope=owner_scope("synthetic-org","synthetic-owner")
    summary=central_growth_summary(ledger,authorized_scope=scope,now=NOW)
    assert summary["execution_counts"]["SUCCEEDED"]==1
    assert summary["latest_job_records"][0]["job"]=="product_review"
    assert ledger.recent(scope=owner_scope("synthetic-org","other"))==[]
    assert run_once({**env,"NOVA_COMMERCE_GROWTH_COMMERCIAL_REVIEW_ENABLED":"false"},now=NOW,supplied_commercial=[inputs()])["status"]=="DISABLED"

def test_commercial_worker_invalid_batch_no_partial_reports(tmp_path):
    from app.core.nova.commerce_growth_advisory_job import run_commercial_review
    from app.core.nova.commerce_growth_ledger import ExecutionLedger
    ledger=ExecutionLedger(tmp_path/"commercial.sqlite")
    result=run_commercial_review(ledger,scope="synthetic",now=NOW,supplied_reviews=[inputs(),{}],enabled=True)
    assert result["status"]=="FAILED"
    assert result["reports"]==[]
    assert ledger.recent(scope="synthetic")[0]["status"]=="FAILED"
    assert run_commercial_review(ledger,scope="synthetic",now=NOW,supplied_reviews=[inputs()],enabled=True)["status"]=="FAILED"
    assert run_commercial_review(ledger,scope="synthetic",now=NOW,supplied_reviews=[],enabled=True)["status"]=="CONFIGURATION_REQUIRED"


def evidence_package():
    import json
    from dataclasses import asdict,is_dataclass
    from app.core.nova.commerce_growth_readonly import owner_scope
    row=inputs()
    for section in row.values():section.pop("now",None)
    def encode(value):
        if is_dataclass(value):return asdict(value)
        if isinstance(value,datetime):return value.isoformat()
        raise TypeError("Unsupported fixture")
    return json.loads(json.dumps({"schema_version":1,"scope":owner_scope("synthetic-org","synthetic-owner"),"source_mode":"owner_supplied_unverified","reviews":[row]},default=encode))

def test_evidence_worker_end_to_end(tmp_path):
    import json
    from app.core.nova.commerce_growth_worker import run_once
    from app.core.nova.commerce_growth_ledger import ExecutionLedger
    path=tmp_path/"evidence.sqlite"
    ledger=ExecutionLedger(path)
    doc=evidence_package()
    env={"APP_ENV":"staging","AMICOR_ENVIRONMENT":"staging","NOVA_COMMERCE_GROWTH_WORKER_ENABLED":"true",
         "NOVA_COMMERCE_GROWTH_JOB":"product_review","NOVA_COMMERCE_GROWTH_COMMERCIAL_REVIEW_ENABLED":"true",
         "NOVA_COMMERCE_GROWTH_OWNER_ORG":"synthetic-org","NOVA_COMMERCE_GROWTH_OWNER_USER_ID":"synthetic-owner",
         "NOVA_COMMERCE_GROWTH_LEDGER":str(path)}
    raw=json.dumps(doc).encode()
    assert run_once({**env,"NOVA_COMMERCE_GROWTH_OWNER_USER_ID":"other"},now=NOW,commercial_evidence=raw)["status"]=="CONFIGURATION_REQUIRED"
    assert run_once(env,now=NOW,commercial_evidence=raw,supplied_commercial=[inputs()])["status"]=="CONFIGURATION_REQUIRED"
    assert ledger.recent(scope=doc["scope"])==[]
    r=run_once(env,now=NOW,commercial_evidence=raw)
    assert r["status"]=="SUCCEEDED" and r["reports"][0]["status"]=="OWNER_REVIEW"
    assert r["reports"][0]["revenue_verified"] is False
    assert run_once(env,now=NOW,commercial_evidence=raw)["status"]=="DUPLICATE_SUPPRESSED"
    assert len(ledger.recent(scope=doc["scope"]))==1

@pytest.mark.parametrize("change",["wrong_scope","source_mode","schema","unknown_field","bool_amount","string_amount","bad_date","empty_batch","oversized_batch","bad_currency"])
def test_evidence_rejects_invalid_package(change):
    import json
    from app.core.nova.commerce_growth_evidence import parse_commercial_evidence
    doc=evidence_package()
    scope=doc["scope"]
    row=doc["reviews"][0]
    if change=="wrong_scope":doc["scope"]="other"
    elif change=="source_mode":doc["source_mode"]="verified_live"
    elif change=="schema":doc["schema_version"]=True
    elif change=="unknown_field":row["launch_inputs"]["product"]["secret"]="fixture"
    elif change=="bool_amount":row["launch_inputs"]["product"]["sale_minor"]=True
    elif change=="string_amount":row["launch_inputs"]["product"]["sale_minor"]="3000"
    elif change=="bad_date":row["launch_inputs"]["supplier"]["observed_at"]="2026-12-04"
    elif change=="empty_batch":doc["reviews"]=[]
    elif change=="oversized_batch":doc["reviews"]=[row]*101
    elif change=="bad_currency":row["experiment_inputs"]["currency"]=123
    with pytest.raises(ValueError):parse_commercial_evidence(json.dumps(doc).encode(),authorized_scope=scope)

@pytest.mark.parametrize("raw",[b'{"a":1,"a":2}',b'{"x":NaN}',b'\xff',b'',b'x'*1000001])
def test_evidence_rejects_malformed_bytes(raw):
    from app.core.nova.commerce_growth_evidence import parse_commercial_evidence
    with pytest.raises(ValueError):parse_commercial_evidence(raw,authorized_scope="fixture")
