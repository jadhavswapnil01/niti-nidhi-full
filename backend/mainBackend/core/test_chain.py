"""Certificates on a blockchain: issuer-signed credentials (Ed25519, eddsa-jcs-2022), batches anchored as Merkle
roots in the NitiNidhiRegistry contract, revocation on chain, and the public verify page's checks.

The chain itself is replaced by FakeChain here (same methods as core.chain.Chain); run/chain-e2e.ps1 checks the
real contract on the local Anvil node."""
import json
import shutil
import tempfile
from unittest import mock

from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import chain as chain_mod
from . import credentials, merkle
from .models import ChainBatch, IssuedDocument, Location, User

TMP = tempfile.mkdtemp()


class FakeChain:
    """In memory: what the contract stores, and whether the node answers."""
    chain_id = 31337
    address = '0x' + '11' * 20
    explorer = ''

    def __init__(self):
        self.roots, self.revoked, self.down, self.txs, self.reads = {}, {}, False, 0, 0

    def _check(self):
        if self.down:
            raise chain_mod.ChainUnavailable('node not reachable')

    def anchor(self, root, count):
        self._check()
        self.txs += 1
        self.roots[root] = 1_800_000_000 + self.txs
        return {'tx': f'0x{self.txs:064x}', 'block': 100 + self.txs, 'timestamp': self.roots[root]}

    def revoke(self, leaf, code='revoked'):
        self._check()
        self.txs += 1
        self.revoked[leaf] = True
        return {'tx': f'0x{self.txs:064x}', 'block': 100 + self.txs}

    def anchored_at(self, root):
        self._check()
        self.reads += 1
        return self.roots.get(root, 0)

    def is_revoked(self, leaf):
        self._check()
        self.reads += 1
        return self.revoked.get(leaf, False)

    def check(self, proof, root, leaf):
        """The contract's check(): the proof is verified on chain too."""
        self._check()
        self.reads += 1
        recorded = self.roots.get(root, 0)
        return merkle.verify(proof, root, leaf) and bool(recorded), recorded, self.revoked.get(leaf, False)


class MerkleTests(TestCase):
    def test_every_leaf_proves_into_the_root(self):
        for n in (1, 2, 3, 5, 8):
            leaves = [merkle.leaf('aa' * 32 if i % 2 else 'bb' * 32, f'{i:064x}') for i in range(n)]
            root, proofs = merkle.build(leaves)
            for lf, proof in zip(leaves, proofs):
                self.assertTrue(merkle.verify(proof, root, lf), n)
            self.assertFalse(merkle.verify(proofs[0], root, merkle.leaf('cc' * 32, '00' * 32)))

    def test_leaf_depends_on_the_credential_and_the_pdf(self):
        self.assertNotEqual(merkle.leaf('aa' * 32, 'bb' * 32), merkle.leaf('aa' * 32, 'bc' * 32))


@override_settings(ISSUER_KEY_FILE=f'{TMP}/issuer.pem')
class CredentialTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TMP, ignore_errors=True)
        super().tearDownClass()

    def make(self):
        facts = {'type': 'income_certificate', 'type_label': 'Income Certificate', 'holder': 'Asha Patil',
                 'aadhaar_masked': 'XXXXXXXX1234', 'authority': 'Paud Gram Panchayat', 'issued_on': '2026-11-13',
                 'expires_on': None, 'details': {'annual_income': '90000'}}
        return credentials.sign(credentials.build('0xabc', facts, 'ff' * 32))

    def test_signed_credential_verifies_and_any_change_breaks_it(self):
        cred = self.make()
        self.assertEqual(cred['proof']['cryptosuite'], 'eddsa-jcs-2022')
        self.assertTrue(credentials.verify(cred))
        changed = json.loads(json.dumps(cred))
        changed['credentialSubject']['name'] = 'Someone Else'
        self.assertFalse(credentials.verify(changed))

    def test_public_key_is_published_without_the_secret(self):
        doc = credentials.issuer_document('https://x.example')
        self.assertTrue(doc['verificationMethod'][0]['publicKeyMultibase'].startswith('z6Mk'))  # ed25519 multikey
        self.assertNotIn('PRIVATE', json.dumps(doc))


@override_settings(ISSUER_KEY_FILE=f'{TMP}/issuer.pem', PUSH_ENABLED=False)
class AnchoringTests(TestCase):
    def setUp(self):
        self._media = tempfile.mkdtemp()
        self._ov = override_settings(MEDIA_ROOT=self._media)
        self._ov.enable()
        self.chain = FakeChain()
        self._patch = mock.patch.object(chain_mod, 'get_chain', return_value=self.chain)
        self._patch.start()
        self.loc = Location.objects.create(name='Paud', latitude=18.5, longitude=73.6, type='village', panchayat_name='Paud Gram Panchayat')
        self.admin = User.objects.create_user('zp_c', password='Pass@12345', role='zilla_parishad_admin', phone_number='+919000000801')
        self.citizen = User.objects.create_user('cz_c', password='Pass@12345', role='citizen', phone_number='+919000000802')
        self.api = APIClient()

    def tearDown(self):
        self._patch.stop()
        self._ov.disable()
        shutil.rmtree(self._media, ignore_errors=True)

    def issue(self, name='Asha Patil'):
        self.api.force_authenticate(self.admin)
        r = self.api.post('/api/documents/issue/', {
            'document_type': 'income_certificate', 'citizen_phone': '+919000000802', 'citizen_aadhaar': '123412341234',
            'citizen_name': name, 'details': {'annual_income': '90000'}, 'location': str(self.loc.id)}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        return IssuedDocument.objects.get(pk=r.json()['id'])

    def verify(self, doc):
        return APIClient().get(f'/api/verify/{doc.blockchain_hash}/').json()

    def checks(self, doc):
        return {c['key']: c['ok'] for c in self.verify(doc)['checks']}

    def test_issued_certificate_is_signed_and_waits_for_the_next_batch(self):
        doc = self.issue()
        self.assertTrue(credentials.verify(doc.metadata['credential']))
        self.assertEqual(len(doc.metadata['pdf_sha256']), 64)
        c = self.checks(doc)
        self.assertTrue(c['signature'])
        self.assertIsNone(c['blockchain'])  # not anchored yet: neither passed nor failed
        self.assertTrue(self.verify(doc)['valid'])

    def test_batch_is_anchored_with_one_transaction_and_each_proof_checks(self):
        docs = [self.issue(f'Person {i}') for i in range(3)]
        out = chain_mod.anchor_pending()
        self.assertEqual((out['anchored'], self.chain.txs), (3, 1))
        batch = ChainBatch.objects.get()
        for d in docs:
            d.refresh_from_db()
            info = d.metadata['chain']
            self.assertEqual(info['root'], batch.root)
            self.assertTrue(merkle.verify(info['proof'], batch.root, info['leaf']))
            c = self.checks(d)
            self.assertTrue(c['blockchain'] and c['signature'] and c['in_batch'])
        page = self.verify(docs[0])
        self.assertEqual(page['blockchain']['block'], batch.block_number)
        self.assertNotIn('123412341234', json.dumps(page))
        self.assertEqual(chain_mod.anchor_pending()['anchored'], 0)  # nothing new

    def test_only_hashes_go_on_chain(self):
        self.issue()
        with mock.patch.object(self.chain, 'anchor', wraps=self.chain.anchor) as anchor:
            chain_mod.anchor_pending()
        root, count = anchor.call_args.args
        self.assertRegex(root, r'^0x[0-9a-f]{64}$')
        self.assertEqual(count, 1)

    def test_revoking_reaches_the_chain_and_the_page_says_so(self):
        doc = self.issue()
        chain_mod.anchor_pending()
        self.api.post(f'/api/documents/{doc.id}/revoke/', {'reason': 'issued by mistake'}, format='json')
        chain_mod.anchor_pending()
        doc.refresh_from_db()
        self.assertTrue(self.chain.revoked.get(doc.metadata['chain']['leaf']))
        page = self.verify(doc)
        self.assertFalse(page['valid'])
        self.assertFalse({c['key']: c['ok'] for c in page['checks']}['not_revoked'])

    def test_tampered_facts_fail_even_when_anchored(self):
        doc = self.issue()
        chain_mod.anchor_pending()
        doc.refresh_from_db()
        doc.metadata['credential']['credentialSubject']['name'] = 'Someone Else'
        doc.save()
        page = self.verify(doc)
        self.assertFalse(page['valid'])
        self.assertFalse({c['key']: c['ok'] for c in page['checks']}['signature'])

    def test_chain_node_down_does_not_hide_the_other_checks(self):
        doc = self.issue()
        chain_mod.anchor_pending()
        self.chain.down = True
        page = self.verify(doc)
        c = {x['key']: x for x in page['checks']}
        self.assertIsNone(c['blockchain']['ok'])
        self.assertIn('could not', c['blockchain']['detail'].lower())
        self.assertTrue(page['valid'])  # the signature still proves it
        self.assertEqual(chain_mod.anchor_pending().get('error'), 'chain unavailable')

    def test_a_scan_asks_the_chain_once(self):
        doc = self.issue()
        chain_mod.anchor_pending()
        self.chain.reads = 0
        self.assertTrue(self.checks(doc)['blockchain'])
        self.assertEqual(self.chain.reads, 1)

    def test_chain_reset_is_noticed_and_the_batch_anchored_again(self):
        doc = self.issue()
        chain_mod.anchor_pending()
        self.chain.roots.clear()  # a fresh local chain
        self.assertFalse(self.checks(doc)['blockchain'])
        self.assertEqual(chain_mod.anchor_pending()['reanchored'], 1)
        self.assertTrue(self.checks(doc)['blockchain'])

    def test_old_certificate_gets_signed_and_anchored(self):
        doc = self.issue()
        meta = dict(doc.metadata)
        for key in ('credential', 'credential_hash', 'pdf_sha256'):
            meta.pop(key)
        doc.metadata = meta
        doc.save()
        self.assertTrue(self.verify(doc)['valid'])  # the old HMAC check still works
        chain_mod.anchor_pending()
        doc.refresh_from_db()
        self.assertTrue(credentials.verify(doc.metadata['credential']))
        self.assertTrue(self.checks(doc)['blockchain'])

    def test_html_page_lists_the_checks(self):
        doc = self.issue()
        chain_mod.anchor_pending()
        html = APIClient().get(f'/api/verify/{doc.blockchain_hash}/', HTTP_ACCEPT='text/html').content.decode()
        self.assertIn('Recorded on the blockchain', html)
        self.assertIn('Signed by the issuing office', html)
        self.assertIn(doc.metadata['pdf_sha256'], html)  # for checking a PDF file in the browser

    def test_app_and_dashboard_see_whether_it_is_recorded(self):
        doc = self.issue()
        self.api.force_authenticate(self.citizen)
        # the list both clients read (/api/documents/<id>/ is the older Aadhaar lookup)
        mine = lambda: self.api.get('/api/documents/').json()['results'][0]['blockchain']  # noqa: E731
        self.assertFalse(mine()['recorded'])
        chain_mod.anchor_pending()
        info = mine()
        batch = ChainBatch.objects.get()
        self.assertEqual((info['recorded'], info['block'], info['tx']), (True, batch.block_number, batch.tx_hash))
        self.assertFalse(info['revoked_on_chain'])

    def test_holder_can_download_the_credential_but_strangers_cannot(self):
        doc = self.issue()
        self.api.force_authenticate(self.citizen)
        r = self.api.get(f'/api/documents/{doc.id}/credential/')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(credentials.verify(r.json()))
        other = User.objects.create_user('cz_o', password='Pass@12345', role='citizen', phone_number='+919000000803')
        self.api.force_authenticate(other)
        self.assertEqual(self.api.get(f'/api/documents/{doc.id}/credential/').status_code, 404)
        self.assertEqual(APIClient().get('/api/verify/issuer/').status_code, 200)
