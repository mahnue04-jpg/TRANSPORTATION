"""Exercise deployment preflight without network or real database credentials."""
import pytest
from app.core.nova import commerce_growth_deployment_preflight as module

READER=(True,True,True,False,False,False,False,False,False,False,False,False)
WORKER=(True,True,True,True,True,False,True,True,False,False,False,False)
class Probe:
    def __init__(self, schema, privileges):
        self.rows=iter((schema,privileges))
        self.queries=[]
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def cursor(self):return self
    def execute(self,sql):self.queries.append(sql.strip())
    def fetchone(self):return next(self.rows)

def install(monkeypatch, *, schema=(True,True,True), privileges=READER):
    probe=Probe(schema,privileges)
    configs=[]
    def factory(env):
        configs.append(env)
        return lambda:probe
    monkeypatch.setattr(module,"runtime_connection_factory",factory)
    return probe,configs

@pytest.mark.parametrize("reader,privileges",[(True,READER),(False,WORKER)])
def test_valid_role(monkeypatch,reader,privileges):
    probe,_=install(monkeypatch,privileges=privileges)
    result=module.check_database({},reader=reader)
    assert result["status"]=="PASS"
    assert result["read_only_probe"] is True
    assert result["scheduler_activation_verified"] is False
    assert result["live_discovery_verified"] is False
    assert probe.queries[0]=="SET TRANSACTION READ ONLY"
    assert all(q.startswith("SELECT") for q in probe.queries[1:])

@pytest.mark.parametrize("schema",[(False,True,True),(True,False,True),(True,True,False)])
def test_missing_schema_or_readonly(monkeypatch,schema):
    install(monkeypatch,schema=schema)
    assert module.check_database({},reader=True)["status"]=="BLOCKED"

@pytest.mark.parametrize("index",[0,1,2,5,8,9,10,11])
def test_missing_read_or_excess_privilege(monkeypatch,index):
    privileges=list(READER)
    privileges[index]=not privileges[index]
    install(monkeypatch,privileges=tuple(privileges))
    assert module.check_database({},reader=True)["status"]=="BLOCKED"

@pytest.mark.parametrize("reader,privileges",[(True,WORKER),(False,READER)])
def test_wrong_role(monkeypatch,reader,privileges):
    install(monkeypatch,privileges=privileges)
    assert module.check_database({},reader=reader)["status"]=="BLOCKED"

def test_reader_uses_separate_credentials(monkeypatch):
    _,configs=install(monkeypatch)
    env={"NOVA_COMMERCE_GROWTH_POSTGRES_DSN":"worker-fixture",
         "NOVA_COMMERCE_GROWTH_SUMMARY_POSTGRES_DSN":"reader-fixture"}
    assert module.check_database(env,reader=True)["status"]=="PASS"
    assert configs[0]["NOVA_COMMERCE_GROWTH_POSTGRES_DSN"]=="reader-fixture"
    assert env["NOVA_COMMERCE_GROWTH_POSTGRES_DSN"]=="worker-fixture"

def test_connection_error_is_sanitized(monkeypatch):
    def failure(env):raise RuntimeError("private-secret")
    monkeypatch.setattr(module,"runtime_connection_factory",failure)
    result=module.check_database({})
    assert result["status"]=="BLOCKED"
    assert "private-secret" not in str(result)
