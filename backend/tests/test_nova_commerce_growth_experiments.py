from dataclasses import replace
from datetime import datetime,timezone,timedelta
import pytest
from app.core.nova.commerce_growth_experiments import ExperimentArm,review_experiment
NOW=datetime(2026,12,4,tzinfo=timezone.utc)
C=ExperimentArm("control",300,20,10000,3000)
V=ExperimentArm("variant",300,30,15000,4000)
def review(**kw):
    args=dict(control=C,variant=V,currency="USD",started_at=NOW-timedelta(days=8),ended_at=NOW,now=NOW)
    args.update(kw)
    return review_experiment(**args)
def test_review():
    r=review()
    assert r["status"]=="OWNER_REVIEW"
    assert r["variant"]["contribution_minor"]==11000
    assert not any(r[k] for k in ("statistical_significance_established","randomization_verified","revenue_authentication_performed","rollout_authorized","marketing_spend_authorized"))
@pytest.mark.parametrize("changes,reason",[
    ({"visitors":100},"INSUFFICIENT_SAMPLE"),
    ({"conversions":5},"INSUFFICIENT_CONVERSIONS"),
    ({"cost_minor":20000},"NONPOSITIVE_VARIANT_CONTRIBUTION"),
    ({"conversions":15},"NO_JOINT_CONVERSION_AND_CONTRIBUTION_IMPROVEMENT"),
    ({"revenue_minor":5000},"NO_JOINT_CONVERSION_AND_CONTRIBUTION_IMPROVEMENT")])
def test_hold(changes,reason):
    assert reason in review(variant=replace(V,**changes))["reasons"]
def test_short_window():
    assert "SHORT_OBSERVATION_WINDOW" in review(started_at=NOW-timedelta(days=2))["reasons"]
@pytest.mark.parametrize("changes",[{"visitors":-1},{"conversions":301},{"cost_minor":-1},{"name":"control"}])
def test_invalid(changes):
    with pytest.raises(ValueError):review(variant=replace(V,**changes))
def test_sample_floor():
    with pytest.raises(ValueError):review(minimum_visitors=1)
