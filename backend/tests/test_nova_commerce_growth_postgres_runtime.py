"""Runtime configuration tests; no external database connections."""
import pytest
from app.core.nova.commerce_growth_postgres_runtime import runtime_connection_factory
from app.core.nova.commerce_growth_worker import run_once

BASE={"APP_ENV":"staging","AMICOR_ENVIRONMENT":"staging",
      "NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED":"true",
      "NOVA_COMMERCE_GROWTH_POSTGRES_HOST":"example.invalid",
      "NOVA_COMMERCE_GROWTH_POSTGRES_DATABASE":"nova_commerce_staging_test",
      "NOVA_COMMERCE_GROWTH_POSTGRES_USER":"nova_commerce_staging_worker",
      "NOVA_COMMERCE_GROWTH_POSTGRES_DSN":"postgresql://nova_commerce_staging_worker:fixture@example.invalid/nova_commerce_staging_test?sslmode=verify-full"}

@pytest.mark.parametrize("change",[
    {"APP_ENV":"production"},{"AMICOR_ENVIRONMENT":"production"},
    {"NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED":"false"},
    {"NOVA_COMMERCE_GROWTH_POSTGRES_HOST":"other.invalid"},
    {"NOVA_COMMERCE_GROWTH_POSTGRES_DATABASE":"amicor_prod"},
    {"NOVA_COMMERCE_GROWTH_POSTGRES_USER":"admin"},
    {"NOVA_COMMERCE_GROWTH_POSTGRES_DSN":""},
    {"NOVA_COMMERCE_GROWTH_POSTGRES_DSN":BASE["NOVA_COMMERCE_GROWTH_POSTGRES_DSN"].replace("verify-full","require")},
    {"NOVA_COMMERCE_GROWTH_POSTGRES_DSN":BASE["NOVA_COMMERCE_GROWTH_POSTGRES_DSN"]+"&hostaddr=127.0.0.1"},
])
def test_reject_configuration(change):
    pytest.importorskip("psycopg")
    with pytest.raises(ValueError) as exc:
        runtime_connection_factory({**BASE,**change})
    assert "fixture" not in str(exc.value)

def test_factory_is_lazy(monkeypatch):
    psycopg=pytest.importorskip("psycopg")
    monkeypatch.setattr(psycopg,"connect",lambda *a,**k:pytest.fail("unexpected connection"))
    assert callable(runtime_connection_factory(BASE))

@pytest.mark.parametrize("matches",[True,False])
def test_database_identity(monkeypatch,matches):
    psycopg=pytest.importorskip("psycopg")
    class Cursor:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def execute(self,sql):assert sql=="SELECT current_database(), current_user"
        def fetchone(self):
            return (BASE["NOVA_COMMERCE_GROWTH_POSTGRES_DATABASE"] if matches else "wrong",
                    BASE["NOVA_COMMERCE_GROWTH_POSTGRES_USER"])
    class DB:
        closed=False
        rolled_back=False
        def cursor(self):return Cursor()
        def rollback(self):self.rolled_back=True
        def close(self):self.closed=True
    db=DB()
    monkeypatch.setattr(psycopg,"connect",lambda *a,**k:db)
    factory=runtime_connection_factory(BASE)
    if matches:
        assert factory() is db
        assert db.rolled_back
    else:
        with pytest.raises(RuntimeError):factory()
        assert db.closed

def test_worker_missing_runtime_config():
    env={"APP_ENV":"staging","AMICOR_ENVIRONMENT":"staging",
         "NOVA_COMMERCE_GROWTH_WORKER_ENABLED":"true",
         "NOVA_COMMERCE_GROWTH_WEBSITE_ENABLED":"true",
         "NOVA_COMMERCE_GROWTH_STORAGE":"postgres",
         "NOVA_COMMERCE_GROWTH_POSTGRES_CONFIRMED":"true",
         "NOVA_COMMERCE_GROWTH_OWNER_ORG":"org",
         "NOVA_COMMERCE_GROWTH_OWNER_USER_ID":"owner"}
    assert run_once(env,fetcher=lambda _:pytest.fail("unexpected fetch"))["status"]=="CONFIGURATION_REQUIRED"
