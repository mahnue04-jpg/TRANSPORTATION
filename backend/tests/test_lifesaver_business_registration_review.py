import unittest
from types import SimpleNamespace
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from fastapi import HTTPException
from app.modules.lifesaver.business_schema_review import provision_review_schema
from app.modules.lifesaver.business_registration import register_business

class RegistrationReview(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite:///:memory:")
        provision_review_schema(self.engine, isolated_review_confirmed=True)
        self.db = Session(self.engine)
        self.ctx = SimpleNamespace(organization_id="org-a", user_id="actor-a")
    def tearDown(self):
        self.db.close()
        self.engine.dispose()
    def register(self, ctx=None, segment="clinic"):
        return register_business(self.db, ctx or self.ctx, request_key="test-key", segment=segment, services=["appointments"])
    def test_idempotent(self):
        first = self.register()["id"]
        self.db.close()
        self.db = Session(self.engine)
        self.assertEqual(first, self.register()["id"])
    def test_conflict(self):
        self.register()
        with self.assertRaises(HTTPException) as e:
            self.register(segment="dental")
        self.assertEqual(e.exception.status_code,409)
    def test_actor_isolation(self):
        self.register()
        with self.assertRaises(HTTPException) as e:
            self.register(SimpleNamespace(organization_id="org-a",user_id="actor-b"))
        self.assertEqual(e.exception.status_code,404)
    def test_tenant_isolation(self):
        self.assertNotEqual(self.register()["id"],self.register(SimpleNamespace(organization_id="org-b",user_id="actor-a"))["id"])
    def test_activation_blocked(self):
        result = self.register()
        self.assertFalse(result["payment_enabled"])
        self.assertFalse(result["customer_activated"])
