"""Local proof of isolated D1-compatible atomic fulfillment; no network calls."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

HERE=Path(__file__).parent
SID="cs_test_a1"
class DurableStorageProof(unittest.TestCase):
    def setUp(self):
        self.directory=tempfile.TemporaryDirectory()
        self.path=Path(self.directory.name)/"test.sqlite"
        self.db=sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((HERE/"software-delivery-schema.sql").read_text())
        self.db.executescript((HERE/"voiceledger-test-storage.sql").read_text())
        self.db.execute("INSERT INTO voiceledger_test_orders(session_id,order_id,email,customer_use,price_id,created_at) VALUES(?,?,?,?,?,?)",(SID,"order1","test@example.invalid","personal","price_test",1))
        self.db.commit()
    def tearDown(self):
        self.db.close()
        self.directory.cleanup()
    def seed_entitlement(self,sku="voiceledger_pro",state="active"):
        self.db.execute("INSERT INTO entitlements VALUES(?,?,?,?,?,?,?,?,?,?)",("ent1",sku,SID,"test@example.invalid","1",1,2,3,state,"hash"))
        self.db.commit()
    def complete(self,event="evt_1"):
        self.db.execute("INSERT INTO voiceledger_test_events VALUES(?,?,?,?) ON CONFLICT(event_id) DO NOTHING",(event,SID,"checkout.session.completed",2))
        self.db.commit()
    def count(self,table):
        return self.db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]
    def test_persists_after_close_and_reopen(self):
        self.seed_entitlement()
        self.complete()
        self.db.close()
        self.db=sqlite3.connect(self.path)
        self.assertEqual(self.count("voiceledger_test_events"),1)
        self.assertEqual(self.count("voiceledger_test_outbox"),1)
        self.assertEqual(self.db.execute("SELECT state FROM voiceledger_test_orders").fetchone()[0],"paid")
    def test_duplicate_event_and_distinct_event_same_session(self):
        self.seed_entitlement()
        self.complete()
        self.complete()
        self.complete("evt_2")
        self.assertEqual(self.count("voiceledger_test_events"),2)
        self.assertEqual(self.count("voiceledger_test_outbox"),1)
    def test_no_entitlement_rolls_back(self):
        with self.assertRaises(sqlite3.IntegrityError): self.complete()
        self.db.rollback()
        self.assertEqual(self.count("voiceledger_test_events"),0)
        self.assertEqual(self.count("voiceledger_test_outbox"),0)
    def test_cross_product_entitlement_rejected(self):
        self.seed_entitlement("cfss_budget_copilot")
        with self.assertRaises(sqlite3.IntegrityError): self.complete()
        self.db.rollback()
        self.assertEqual(self.count("voiceledger_test_events"),0)
    def test_revoked_order_not_revived(self):
        self.seed_entitlement()
        self.complete()
        self.db.execute("UPDATE voiceledger_test_orders SET state='revoked'")
        self.db.commit()
        with self.assertRaises(sqlite3.IntegrityError): self.complete("evt_2")
        self.db.rollback()
        self.assertEqual(self.count("voiceledger_test_events"),1)
    def test_live_session_rejected(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO voiceledger_test_orders(session_id,order_id,email,customer_use,price_id,created_at) VALUES(?,?,?,?,?,?)",("cs_live_1","order2","test@example.invalid","personal","price_test",1))
    def test_no_raw_token_field(self):
        names=[r[1] for r in self.db.execute("PRAGMA table_info(voiceledger_test_outbox)")]
        self.assertNotIn("token",names)
