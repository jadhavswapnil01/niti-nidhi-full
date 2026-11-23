"""End to end on a real local chain (Anvil). Skipped unless CHAIN_E2E=1 and a node runs at settings.CHAIN_RPC_URL:

    docker start nitinidhi-chain   (run/start-backend.ps1 creates it)
    set CHAIN_E2E=1 && python manage.py test core.test_chain_e2e

Deploys a fresh registry for the test, issues a certificate, anchors it in a real transaction, checks the proof with
the contract's own verify(), revokes it on chain, and makes sure nobody but the issuer can write.
"""
import os
import shutil
import tempfile
import unittest

from django.conf import settings
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import chain as chain_mod
from .models import ChainDeployment, IssuedDocument, Location, User

TMP = tempfile.mkdtemp()


@unittest.skipUnless(os.getenv('CHAIN_E2E') == '1', 'set CHAIN_E2E=1 with a local chain running')
@override_settings(ISSUER_KEY_FILE=f'{TMP}/issuer.pem', MEDIA_ROOT=TMP, PUSH_ENABLED=False)
class LocalChainTests(TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        address, tx = chain_mod.deploy()
        cls.address = address

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TMP, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        ChainDeployment.objects.create(chain_id=settings.CHAIN_ID, address=self.address)
        self.loc = Location.objects.create(name='Paud', latitude=18.5, longitude=73.6, type='village', panchayat_name='Paud Gram Panchayat')
        self.admin = User.objects.create_user('zp_e2e', password='Pass@12345', role='zilla_parishad_admin', phone_number='+919000000901')
        User.objects.create_user('cz_e2e', password='Pass@12345', role='citizen', phone_number='+919000000902')
        self.api = APIClient()
        self.api.force_authenticate(self.admin)

    def test_issue_anchor_verify_revoke_on_a_real_chain(self):
        r = self.api.post('/api/documents/issue/', {
            'document_type': 'income_certificate', 'citizen_phone': '+919000000902', 'citizen_aadhaar': '123412341234',
            'citizen_name': 'Asha Patil', 'details': {'annual_income': '90000'}, 'location': str(self.loc.id)}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        doc = IssuedDocument.objects.get(pk=r.json()['id'])
        stats = chain_mod.anchor_pending()
        self.assertEqual(stats['anchored'], 1, stats)
        doc.refresh_from_db()
        info = doc.metadata['chain']

        c = chain_mod.get_chain()
        proof = [bytes.fromhex(p[2:]) for p in info['proof']]
        root, leaf = bytes.fromhex(info['root'][2:]), bytes.fromhex(info['leaf'][2:])
        included, recorded_at, revoked = c.contract.functions.check(proof, root, leaf).call()
        self.assertTrue(included)
        self.assertGreater(recorded_at, 0)
        self.assertFalse(revoked)

        page = APIClient().get(f'/api/verify/{doc.blockchain_hash}/').json()
        self.assertTrue(page['valid'])
        self.assertTrue(all(ch['ok'] for ch in page['checks']), page['checks'])
        self.assertEqual(page['blockchain']['chain_id'], settings.CHAIN_ID)

        self.api.post(f'/api/documents/{doc.id}/revoke/', {'reason': 'test'}, format='json')
        self.assertEqual(chain_mod.anchor_pending()['revoked'], 1)
        self.assertTrue(c.is_revoked(info['leaf']))
        self.assertFalse(APIClient().get(f'/api/verify/{doc.blockchain_hash}/').json()['valid'])

    def test_only_the_issuer_can_write(self):
        from eth_account import Account
        c = chain_mod.get_chain()
        stranger = Account.from_key('0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d')  # anvil #1
        call = c.contract.functions.anchor(b'\x01' * 32, 1)
        with self.assertRaises(Exception):
            call.call({'from': stranger.address})  # reverts with NotIssuer()
