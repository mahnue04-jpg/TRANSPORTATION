from datetime import date
import io
import unittest
import zipfile
from pathlib import Path
import tempfile

from flow import REGISTRATION_EFFECTIVE
from staging_delivery import (
    COMMERCIAL_SALE,
    RESERVED_BUCKETS,
    DeliveryError,
    StagingDelivery,
    infrastructure_boundary,
    reject_remote_bucket,
)
from staging_runtime import (
    ALLOWED_BUCKET,
    ENV_ACCESS_KEY_ID,
    ENV_D1_API_TOKEN,
    ENV_ENDPOINT,
    ENV_SECRET_ACCESS_KEY,
    authorize_download,
    revocation_effect,
    runtime_boundary,
)


def package_bytes(marker: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("VoiceLedger-Pro/readme.txt", marker)
    return buffer.getvalue()


class StagingDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = StagingDelivery(
            self.root, sku="voiceledger_pro", price_cents=3900, product_name="VoiceLedger Pro",
        )
        self.source = self.root / "source.zip"
        self.source.write_bytes(package_bytes(b"voiceledger-1.7.0-rc.1"))
        self.published = self.store.publish(self.source, "1.7.0-rc.1")
        self.purchased_at = 1_764_720_000

    def tearDown(self):
        self.tmp.cleanup()

    def proof(self, **changes):
        item = {
            "livemode": False,
            "payment_status": "paid",
            "status": "complete",
            "mode": "payment",
            "currency": "usd",
            "sku": "voiceledger_pro",
            "session_id": "cs_test_voiceledger_delivery_1",
            "email": "buyer@example.com",
            "version": "1.7.0-rc.1",
            "amount_subtotal": 3900,
            "amount_tax": 0,
            "amount_total": 3900,
        }
        item.update(changes)
        return item

    def test_terms_boundary_and_purchase_button_stay_blocked(self):
        boundary = infrastructure_boundary()
        self.assertEqual(boundary["commercial_sale"], "BLOCKED")
        self.assertEqual(COMMERCIAL_SALE, "BLOCKED")
        self.assertFalse(boundary["subscription"])
        self.assertEqual(boundary["refund_window_days"], 14)
        self.assertEqual(boundary["support_months"], 12)
        self.assertEqual(boundary["version_access"], "purchased_version_indefinite")
        self.assertFalse(boundary["remote_writes"])
        self.assertEqual(set(boundary["reserved_buckets"]), set(RESERVED_BUCKETS))
        self.assertEqual(REGISTRATION_EFFECTIVE, date(2027, 1, 1))
        for bucket in RESERVED_BUCKETS:
            with self.assertRaises(DeliveryError):
                reject_remote_bucket(bucket)
        page = Path(__file__).resolve().parents[1] / "website" / "store" / "index.html"
        html = page.read_text(encoding="utf-8")
        self.assertIn("Purchase unavailable — live sales disabled", html)
        self.assertIn("disabled", html)
        source = Path(__file__).with_name("staging_delivery.py").read_text(encoding="utf-8")
        for forbidden in ("boto3", "cloudflarestorage", "operations_private_storage", "sk_live", "whsec_"):
            self.assertNotIn(forbidden, source)
        runtime = runtime_boundary()
        self.assertEqual(runtime["commercial_sale"], "BLOCKED")
        self.assertEqual(runtime["allowed_bucket"], ALLOWED_BUCKET)
        self.assertTrue(runtime["endpoint_required"])
        self.assertFalse(runtime["d1_uses_r2_secret"])
        self.assertEqual(ENV_ACCESS_KEY_ID, "SOFTWARE_DELIVERY_R2_ACCESS_KEY_ID")
        self.assertEqual(ENV_SECRET_ACCESS_KEY, "SOFTWARE_DELIVERY_R2_SECRET_ACCESS_KEY")
        self.assertEqual(ENV_ENDPOINT, "SOFTWARE_DELIVERY_R2_ENDPOINT")
        self.assertIn(ENV_D1_API_TOKEN, runtime["environment"])
        runtime_source = Path(__file__).with_name("staging_runtime.py").read_text(encoding="utf-8")
        for forbidden in ("sk_live", "whsec_", "operations_private_storage"):
            self.assertNotIn(forbidden, runtime_source)
        with self.assertRaises(DeliveryError):
            authorize_download(
                {"state": "revoked", "token_hash": "abc"},
                "token",
                "a" * 64,
                "a" * 64,
            )
        with self.assertRaises(DeliveryError):
            revocation_effect("refund", now=1_800_000_000, refund_until=1_765_929_600)
        self.assertEqual(
            revocation_effect("chargeback", now=1_800_000_000, refund_until=1_765_929_600),
            "revoked",
        )

    def test_authenticated_download_checks_integrity_and_hides_token(self):
        granted = self.store.accept_payment(self.proof(), now=self.purchased_at)
        self.assertEqual(granted["commercial_sale"], "BLOCKED")
        self.assertEqual(granted["access"], "purchased_version_indefinite")
        self.assertEqual(self.store.download(granted["token"], now=self.purchased_at), self.source.read_bytes())
        self.assertNotIn(granted["token"].encode(), self.store.db_path.read_bytes())
        with self.assertRaises(DeliveryError):
            self.store.download("not-a-token", now=self.purchased_at)
        self.store._package_path("1.7.0-rc.1").write_bytes(self.source.read_bytes() + b"tamper")
        with self.assertRaises(DeliveryError):
            self.store.download(granted["token"], now=self.purchased_at)
        with self.store.db() as db:
            count = db.execute("SELECT download_count FROM entitlements").fetchone()[0]
        self.assertEqual(count, 1)

    def test_rejects_live_subscription_wrong_price_and_public_backup(self):
        with self.assertRaises(DeliveryError):
            self.store.accept_payment(self.proof(livemode=True), now=self.purchased_at)
        with self.assertRaises(DeliveryError):
            self.store.accept_payment(self.proof(mode="subscription"), now=self.purchased_at)
        with self.assertRaises(DeliveryError):
            self.store.accept_payment(self.proof(amount_subtotal=3901, amount_total=3901), now=self.purchased_at)
        with self.assertRaises(DeliveryError):
            self.store.publish(self.source, "../public")
        self.store.public.mkdir()
        with self.assertRaises(DeliveryError):
            self.store.backup(self.store.public / "entitlements.sqlite3")

    def test_recovery_refund_window_and_purchased_version_after_support(self):
        granted = self.store.accept_payment(self.proof(), now=self.purchased_at)
        recovered = self.store.recover(
            granted["entitlement_id"], "buyer@example.com",
            review_reference="recover001", now=self.purchased_at,
        )
        self.assertEqual(recovered["status"], "recovered")
        self.assertEqual(recovered["version"], "1.7.0-rc.1")
        with self.assertRaises(DeliveryError):
            self.store.download(granted["token"], now=self.purchased_at)
        self.assertEqual(self.store.download(recovered["token"], now=self.purchased_at), self.source.read_bytes())
        with self.assertRaises(DeliveryError):
            self.store.recover(
                granted["entitlement_id"], "other@example.com",
                review_reference="recover002", now=self.purchased_at,
            )
        later = self.store.publish(self.write_other(), "1.8.0")
        self.assertNotEqual(later["sha256"], self.published["sha256"])
        self.assertEqual(self.store.download(recovered["token"], now=self.purchased_at), self.source.read_bytes())
        refund_deadline = granted["refund_until"]
        self.assertEqual(self.store.revoke(
            granted["entitlement_id"], reason="refund", review_reference="refund0001", now=refund_deadline,
        ), "revoked")
        with self.assertRaises(DeliveryError):
            self.store.download(recovered["token"], now=refund_deadline)
        second = self.store.accept_payment(
            self.proof(session_id="cs_test_voiceledger_delivery_2"), now=self.purchased_at,
        )
        with self.assertRaises(DeliveryError):
            self.store.revoke(
                second["entitlement_id"], reason="refund",
                review_reference="refund0002", now=second["refund_until"] + 1,
            )
        self.assertEqual(self.store.support_status(second["entitlement_id"], now=self.purchased_at), "updates_included")
        after_support = second["support_until"] + 1
        self.assertEqual(self.store.support_status(second["entitlement_id"], now=after_support), "purchased_version_only")
        renewed = self.store.recover(
            second["entitlement_id"], "buyer@example.com",
            review_reference="recover003", now=after_support,
        )
        self.assertEqual(self.store.download(renewed["token"], now=after_support), self.source.read_bytes())
        with self.assertRaises(DeliveryError):
            self.store.revoke(
                second["entitlement_id"], reason="refund",
                review_reference="refundlate1", now=after_support,
            )
        self.assertEqual(self.store.revoke(
            second["entitlement_id"], reason="security", review_reference="security01", now=after_support,
        ), "revoked")
        with self.assertRaises(DeliveryError):
            self.store.recover(
                second["entitlement_id"], "buyer@example.com",
                review_reference="recover004", now=after_support,
            )

    def write_other(self) -> Path:
        path = self.root / "other.zip"
        path.write_bytes(package_bytes(b"voiceledger-1.8.0"))
        return path

    def test_chargeback_and_legal_refund_revoke_after_voluntary_window(self):
        boundary = infrastructure_boundary()
        self.assertEqual(boundary["voluntary_refund_reason"], "refund")
        self.assertEqual(
            set(boundary["later_revocation_reasons"]),
            {"dispute", "chargeback", "security", "legal_refund"},
        )
        later = self.purchased_at + 14 * 24 * 3600 + 60
        chargeback = self.store.accept_payment(
            self.proof(session_id="cs_test_voiceledger_delivery_3"), now=self.purchased_at,
        )
        with self.assertRaises(DeliveryError):
            self.store.revoke(
                chargeback["entitlement_id"], reason="refund",
                review_reference="volunlate", now=later,
            )
        with self.store.db() as db:
            state = db.execute(
                "SELECT state FROM entitlements WHERE entitlement_id=?",
                (chargeback["entitlement_id"],),
            ).fetchone()["state"]
        self.assertEqual(state, "active")
        self.assertEqual(self.store.revoke(
            chargeback["entitlement_id"], reason="chargeback",
            review_reference="charge001", now=later,
        ), "revoked")
        with self.assertRaises(DeliveryError):
            self.store.download(chargeback["token"], now=later)
        legal = self.store.accept_payment(
            self.proof(session_id="cs_test_voiceledger_delivery_4"), now=self.purchased_at,
        )
        self.assertEqual(self.store.revoke(
            legal["entitlement_id"], reason="legal_refund",
            review_reference="legal0001", now=later,
        ), "revoked")
        dispute = self.store.accept_payment(
            self.proof(session_id="cs_test_voiceledger_delivery_5"), now=self.purchased_at,
        )
        self.assertEqual(self.store.revoke(
            dispute["entitlement_id"], reason="dispute",
            review_reference="dispute01", now=later,
        ), "revoked")

    def test_backup_restores_entitlement_after_database_loss(self):
        granted = self.store.accept_payment(self.proof(), now=self.purchased_at)
        backup = self.root / "backups" / "entitlements.sqlite3"
        saved = self.store.backup(backup)
        self.assertEqual(saved["entitlements"], 1)
        self.assertGreater(saved["bytes"], 0)
        self.store.db_path.unlink()
        restored = StagingDelivery(
            self.root, sku="voiceledger_pro", price_cents=3900, product_name="VoiceLedger Pro",
        )
        self.assertEqual(restored.restore(backup)["ok"], 1)
        self.assertEqual(restored.download(granted["token"], now=self.purchased_at), self.source.read_bytes())
        restarted = StagingDelivery(
            self.root, sku="voiceledger_pro", price_cents=3900, product_name="VoiceLedger Pro",
        )
        self.assertEqual(restarted.download(granted["token"], now=self.purchased_at + 10), self.source.read_bytes())


if __name__ == "__main__":
    unittest.main()
