import os
import unittest
from unittest.mock import patch
from flow import CheckoutError
from test_flow import signed_event
from refunded_event_recovery import reconcile

class RefundedRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.env=patch.dict(os.environ,{'VL_CHECKOUT_MODE':'disabled','VL_REFUNDED_EVENT_RECOVERY':'evt_refunded:cs_test_refunded','VL_STRIPE_WEBHOOK_SECRET':'whsec_test_secret'})
        self.env.start(); self.addCleanup(self.env.stop)
        self.responses={
          'checkout/sessions/cs_test_refunded':{'id':'cs_test_refunded','livemode':False,'payment_status':'paid','metadata':{'sku':'voiceledger_pro'},'currency':'usd','amount_subtotal':3900,'total_details':{'amount_tax':0},'amount_total':3900,'payment_intent':'pi_refunded'},
          'payment_intents/pi_refunded':{'id':'pi_refunded','livemode':False,'status':'succeeded','amount_received':3900,'latest_charge':'ch_refunded'},
          'charges/ch_refunded':{'id':'ch_refunded','livemode':False,'payment_intent':'pi_refunded','paid':True,'refunded':True,'amount_refunded':3900,'amount':3900,'disputed':False}}
        self.query=lambda sql,p:{'success':True,'result':[{'success':True,'results':[]}]}
    def run_recovery(self,**kwargs):
        event=signed_event('whsec_test_secret',event_id=kwargs.pop('event_id','evt_refunded'),sid='cs_test_refunded',**kwargs)
        return reconcile(*event,read=self.responses.__getitem__,query=self.query)
    def test_refunded_no_write(self):
        self.assertEqual(self.run_recovery(),'refunded_no_fulfillment')
    def test_unlisted_and_live_rejected(self):
        with self.assertRaises(CheckoutError): self.run_recovery(event_id='evt_other')
        with self.assertRaises(CheckoutError): self.run_recovery(livemode=True)
    def test_partial_refund_rejected(self):
        self.responses['charges/ch_refunded']['amount_refunded']=100
        with self.assertRaises(CheckoutError): self.run_recovery()
    def test_taxed_full_refund_is_reconciled(self):
        tax=352
        total=3900+tax
        self.responses['checkout/sessions/cs_test_refunded'].update(amount_total=total,total_details={'amount_tax':tax})
        self.responses['payment_intents/pi_refunded']['amount_received']=total
        self.responses['charges/ch_refunded'].update(amount=total,amount_refunded=total)
        self.assertEqual(self.run_recovery(),'refunded_no_fulfillment')
    def test_subtotal_refund_of_taxed_charge_rejected(self):
        tax=352
        total=3900+tax
        self.responses['checkout/sessions/cs_test_refunded'].update(amount_total=total,total_details={'amount_tax':tax})
        self.responses['payment_intents/pi_refunded']['amount_received']=total
        self.responses['charges/ch_refunded'].update(amount=total,amount_refunded=3900)
        with self.assertRaises(CheckoutError): self.run_recovery()
    def test_existing_entitlement_rejected(self):
        self.query=lambda sql,p:{'success':True,'result':[{'success':True,'results':[{'session_id':'cs_test_refunded'}]}]}
        with self.assertRaises(CheckoutError): self.run_recovery()
