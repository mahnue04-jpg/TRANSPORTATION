import json
from email.message import Message
import pytest
from app.core.nova import commerce_growth_lead_client as client

SECRET="a"*64

def snapshot():
    return dict(ok=True,source="AMICOR_LEADS",mode="machine_authenticated_aggregate",
        listed_keys=4,selected_keys=4,unreadable_records=0,consented_inquiry_records=3,
        product_counts={"Nova Operations Agent":2,"Nova Growth Agent":1},
        coverage_complete=True,unique_buyers_verified=False,payment_verified=False,
        external_actions_authorized=False)

def no_fetch(*args,**kwargs):
    pytest.fail("Unexpected network request")

def test_disabled():
    assert client.observe_leads(fetcher=no_fetch)["status"]=="DISABLED"

@pytest.mark.parametrize("secret,allow",[(SECRET,False),("",True),("a"*63,True),("A"*64,True),(True,True),("a"*64+"\n",True)])
def test_configuration_gate(secret,allow):
    assert client.observe_leads(secret=secret,enabled=True,allow_live_read=allow,
        fetcher=no_fetch)["status"]=="CONFIGURATION_REQUIRED"

def test_fixture_never_claims_authentication():
    result=client.observe_leads(secret=SECRET,enabled=True,allow_live_read=True,fetcher=lambda key:snapshot())
    assert result["status"]=="OBSERVED"
    assert result["consented_inquiry_records"]==3
    assert result["priorities"][0]["product"]=="Nova Operations Agent"
    assert result["source_mode"]=="injected_fixture"
    assert not any(result[k] for k in ("source_authentication_performed","unique_buyers_verified","revenue_verified","external_actions_authorized"))

@pytest.mark.parametrize("patch",[
    {"mode":"owner_authenticated_aggregate"},{"rows":[{"email":"private@example.org"}]},
    {"payment_verified":True},{"external_actions_authorized":True},{"unique_buyers_verified":True},
    {"consented_inquiry_records":5},{"product_counts":{"private@example.org":3}},
    {"selected_keys":True},{"coverage_complete":1}
])
def test_invalid_response(patch):
    result=client.observe_leads(secret=SECRET,enabled=True,allow_live_read=True,
        fetcher=lambda key:{**snapshot(),**patch})
    assert result["status"]=="FETCH_OR_PARSE_FAILED"
    assert not result["source_authentication_performed"]
    assert "private@example.org" not in str(result)

def test_fetch_failure_sanitized():
    def fail(key):
        raise OSError("private credential "+key)
    result=client.observe_leads(secret=SECRET,enabled=True,allow_live_read=True,fetcher=fail)
    assert result["status"]=="FETCH_OR_PARSE_FAILED"
    assert SECRET not in str(result)

class Response:
    def __init__(self, *, url=client.ENDPOINT,status=200,mime="application/json",encoding="identity",raw=None):
        self.url=url
        self.status=status
        self.headers=Message()
        self.headers["Content-Type"]=mime
        self.headers["Content-Encoding"]=encoding
        self.raw=json.dumps(snapshot()).encode() if raw is None else raw
    def geturl(self):return self.url
    def read(self,n):return self.raw[:n]
    def __enter__(self):return self
    def __exit__(self,*args):return False

def install_opener(monkeypatch,response):
    class Opener:
        def open(self,request,timeout):
            assert request.full_url==client.ENDPOINT
            assert request.get_method()=="GET"
            assert request.get_header("Authorization")=="Bearer "+SECRET
            assert timeout==10
            return response
    def build(proxy,redirect):
        assert proxy.proxies=={}
        assert redirect.redirect_request(None,None,None,None,None,None) is None
        return Opener()
    monkeypatch.setattr(client,"build_opener",build)

def test_transport_contract(monkeypatch):
    install_opener(monkeypatch,Response())
    assert client.fetch(SECRET)==snapshot()

@pytest.mark.parametrize("kwargs",[
    {"url":"https://other.invalid/"},{"status":302},{"mime":"text/html"},
    {"encoding":"gzip"},{"raw":b"x"*(client.MAX_BYTES+1)},{"raw":b"not json"}
])
def test_transport_rejects_unexpected_response(monkeypatch,kwargs):
    install_opener(monkeypatch,Response(**kwargs))
    result=client.observe_leads(secret=SECRET,enabled=True,allow_live_read=True)
    assert result["status"]=="FETCH_OR_PARSE_FAILED"
    assert result["source_authentication_performed"] is False
