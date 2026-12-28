import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from app.modules.lifesaver import business_review_store as store


class IsolatedReviewStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "review.sqlite3"
        self.ctx = SimpleNamespace(organization_id="synthetic-org", user_id="synthetic-actor")

    def tearDown(self):
        self.tmp.cleanup()

    def register(self, ctx=None, segment="clinic", key="test-1"):
        return store.register(self.path, ctx or self.ctx, request_key=key,
                              segment=segment, services=["appointments"])

    def test_registration_persists_across_connections(self):
        one = self.register()
        two = self.register()
        self.assertEqual(one["id"], two["id"])
        self.assertEqual(store.proposal(self.path, self.ctx, one["id"])["id"], one["id"])

    def test_scope_conflict(self):
        self.register()
        with self.assertRaises(store.ReviewError) as err:
            self.register(segment="dental")
        self.assertEqual(err.exception.status, 409)

    def test_actor_and_tenant_isolation(self):
        record = self.register()
        actor = SimpleNamespace(organization_id="synthetic-org", user_id="other")
        tenant = SimpleNamespace(organization_id="other-org", user_id="synthetic-actor")
        for ctx in (actor, tenant):
            with self.assertRaises(store.ReviewError) as err:
                store.proposal(self.path, ctx, record["id"])
            self.assertEqual(err.exception.status, 404)
        with self.assertRaises(store.ReviewError) as err:
            self.register(actor)
        self.assertEqual(err.exception.status, 404)
        self.assertNotEqual(self.register(tenant)["id"], record["id"])

    def test_release_stop(self):
        record = self.register()
        proposal = store.proposal(self.path, self.ctx, record["id"])
        for result in (record, proposal):
            self.assertTrue(result["release_stop"])
            self.assertFalse(result["payment_enabled"])
            self.assertFalse(result["customer_activated"])
        self.assertFalse(proposal["pricing_approved"])
        self.assertEqual(proposal["proposed_cents"], 29900)

    def test_missing_identity_and_invalid_scope(self):
        with self.assertRaises(store.ReviewError) as err:
            self.register(SimpleNamespace(organization_id=None, user_id="actor"))
        self.assertEqual(err.exception.status, 403)
        with self.assertRaises(store.ReviewError) as err:
            self.register(segment="invalid")
        self.assertEqual(err.exception.status, 422)

    def test_review_path_ignores_application_database(self):
        with patch.object(store.tempfile, "gettempdir", return_value=self.tmp.name), patch.dict("os.environ", {"DATABASE_URL": "postgresql://never-connect.invalid/production"}):
            path = store.review_db_path()
            self.assertEqual(path.parent.name, "amicor-health-v3-business-review")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(store.review_db_path(), path)

    def test_symlink_directory_refused(self):
        target = Path(self.tmp.name) / "target"
        target.mkdir()
        (Path(self.tmp.name) / "amicor-health-v3-business-review").symlink_to(target, target_is_directory=True)
        with patch.object(store.tempfile, "gettempdir", return_value=self.tmp.name):
            with self.assertRaises(PermissionError):
                store.review_db_path()
