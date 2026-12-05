import copy
from datetime import datetime, timezone
import pytest
from app.core.nova.commerce_growth_financial_pipeline import reconcile_financial_batch
from app.core.nova.commerce_growth_revenue_job import run_revenue_review
from app.core.nova.commerce_growth_worker import run_once
from app.core.nova.commerce_growth_ledger import ExecutionLedger
from app.core.nova.commerce_growth_readonly import owner_scope
from app.core.nova.commerce_growth_revenue_evidence import PRICES

CATALOG={p:"price_fixture_"+p for p in PRICES}
NOW=datetime(2026,12,5,12,tzinfo=timezone.utc)
def record(product="starter_49",suffix="1"):
    n=PRICES[product]
    p=dict(charge_id="ch_fixture"+suffix,payment_intent_id="pi_fixture"+suffix,customer_id="cus_fixture",
           livemode=True,currency="usd",captured=True,captured_cents=n,refunded_cents=0,disputed=False)
    o=dict(product=product,price_id=CATALOG[product],charge_id=p["charge_id"],payment_intent_id=p["payment_intent_id"],
           customer_id=p["customer_id"],livemode=True,currency="usd",paid_cents=n,quantity=1,paid=True,
           kind="checkout" if product=="starter_49" else "invoice",
           order_id=("cs_live_" if product=="starter_49" else "in_")+suffix,subscription_id="sub_fixture")
    b=dict(charge_id=p["charge_id"],livemode=True,currency="usd",status="available",gross_cents=n,fee_cents=100,net_cents=n-100)
    return dict(payment=p,order=o,balance=b,external_customer_confirmed=True)

def test_all_products_and_duplicates():
    rows=[record(p,str(i)) for i,p in enumerate(PRICES)]
    r=reconcile_financial_batch(rows+copy.deepcopy(rows),catalog=CATALOG)
    assert r["candidate_count"]==4
    assert r["candidate_gross_cents"]==sum(PRICES.values())
    assert r["candidate_net_cents"]==sum(PRICES.values())-400
    assert r["verified_revenue_cents"] is None
    assert not r["first_external_revenue_verified"]
    assert not r["provider_authentication_performed"]

@pytest.mark.parametrize("section,key,value",[
    ("payment","refunded_cents",1),("payment","disputed",True),
    ("payment","livemode",False),("order","customer_id","cus_other"),
    ("order","price_id","price_other"),("balance","status","pending"),
    ("balance","charge_id","ch_other"),("balance","net_cents",1),
    ("balance","fee_cents",-1),("balance","livemode",False),
])
def test_held_evidence(section,key,value):
    row=record()
    row[section][key]=value
    r=reconcile_financial_batch([row],catalog=CATALOG)
    assert r["candidate_count"]==0 and r["held_charge_count"]==1

def test_conflict_and_unknown_customer():
    a=record()
    b=copy.deepcopy(a)
    b["external_customer_confirmed"]=False
    for rows in ([a,b],[b,a],[b]):
        r=reconcile_financial_batch(rows,catalog=CATALOG)
        assert r["candidate_count"]==0 and r["held_charge_count"]==1

def test_worker_scoped_counts_only(tmp_path):
    path=tmp_path/"ledger.db"
    ledger=ExecutionLedger(path)
    env=dict(APP_ENV="staging",AMICOR_ENVIRONMENT="staging",
        NOVA_COMMERCE_GROWTH_WORKER_ENABLED="true",NOVA_COMMERCE_GROWTH_JOB="revenue_review",
        NOVA_COMMERCE_GROWTH_REVENUE_REVIEW_ENABLED="true",NOVA_COMMERCE_GROWTH_OWNER_ORG="org",
        NOVA_COMMERCE_GROWTH_OWNER_USER_ID="owner",NOVA_COMMERCE_GROWTH_LEDGER=str(path))
    args=dict(now=NOW,supplied_financial=[record()],financial_catalog=CATALOG)
    result=run_once(env,**args)
    assert result["status"]=="SUCCEEDED"
    assert result["counts"]==dict(observed=1,qualified=0,held=1,errors=0)
    assert result["verified_revenue_cents"] is None
    assert run_once(env,**args)["status"]=="DUPLICATE_SUPPRESSED"
    assert len(ledger.recent(scope=owner_scope("org","owner")))==1
    assert ledger.recent(scope=owner_scope("org","other"))==[]
    assert run_once(dict(env,APP_ENV="production"),**args)["status"]=="DISABLED"
    assert run_once(dict(env,NOVA_COMMERCE_GROWTH_REVENUE_REVIEW_ENABLED="false"),**args)["status"]=="DISABLED"
    assert run_once(env,now=NOW)["status"]=="CONFIGURATION_REQUIRED"

def test_direct_job_disabled(tmp_path):
    ledger=ExecutionLedger(tmp_path/"ledger.db")
    assert run_revenue_review(ledger,scope="owner",now=NOW,records=[],catalog=CATALOG)["status"]=="DISABLED"
    assert ledger.recent(scope="owner")==[]


@pytest.mark.parametrize("identity",["intent","order"])
@pytest.mark.parametrize("reverse",[False,True])
def test_cross_charge_collision_holds_both(identity,reverse):
    a,b=record(suffix="1"),record(suffix="2")
    if identity=="intent":
        b["payment"]["payment_intent_id"]=a["payment"]["payment_intent_id"]
        b["order"]["payment_intent_id"]=a["order"]["payment_intent_id"]
    else:
        b["order"]["order_id"]=a["order"]["order_id"]
    rows=[a,b,record(suffix="3")]
    if reverse:
        rows.reverse()
    r=reconcile_financial_batch(rows,catalog=CATALOG)
    assert r["candidate_count"]==1 and r["held_charge_count"]==2
    assert r["candidate_gross_cents"]==PRICES["starter_49"]
    assert r["verified_revenue_cents"] is None

@pytest.mark.parametrize("reverse",[False,True])
def test_numeric_boolean_duplicate_conflict(reverse):
    a=record()
    b=copy.deepcopy(a)
    b["external_customer_confirmed"]=1
    rows=[a,b] if not reverse else [b,a]
    r=reconcile_financial_batch(rows,catalog=CATALOG)
    assert r["candidate_count"]==0 and r["held_charge_count"]==1

def test_conflicting_duplicate_cannot_hide_shared_order():
    a,b=record(suffix="1"),record(suffix="2")
    conflict=copy.deepcopy(a)
    conflict["order"]["order_id"]=b["order"]["order_id"]
    r=reconcile_financial_batch([a,conflict,b],catalog=CATALOG)
    assert r["candidate_count"]==0 and r["held_charge_count"]==2

def test_distinct_orders_same_customer_allowed():
    r=reconcile_financial_batch([record(suffix="1"),record(suffix="2")],catalog=CATALOG)
    assert r["candidate_count"]==2 and r["held_charge_count"]==0

def test_nonfinite_evidence_held():
    row=record()
    row["balance"]["fee_cents"]=float("nan")
    r=reconcile_financial_batch([row],catalog=CATALOG)
    assert r["candidate_count"]==0 and r["held_charge_count"]==1
