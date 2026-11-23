"""Certificates recorded on a blockchain (the NitiNidhiRegistry contract, core/contracts/).

How it fits together (Blockcerts-style batching, W3C Verifiable Credentials):
  issue      core.documents signs a credential (core.credentials) and stores the PDF's SHA-256.
  anchor     the scheduler's `anchor` job (anchor_pending, every 2 min) takes certificates not yet in the current
             contract, makes a Merkle tree of their leaves (core.merkle) and records the root in ONE transaction.
             Each certificate keeps its leaf, proof and root in metadata['chain'].
  revoke     revoking in the dashboard marks the certificate; the next job run records the revocation on chain.
  verify     the public page (/api/verify/<hash>/) checks the signature, the Merkle proof, that the root is on chain
             (block and time), that it is not revoked (database and chain) and not expired. If the node cannot be
             reached it says so and still shows the other checks.
Only hashes go on chain, never names or Aadhaar numbers.

Local by default: Anvil (Foundry) in Docker, started by run/start-backend.ps1. `manage.py chain_setup` deploys the
contract and stores it as a ChainDeployment. The Polygon Amoy testnet only needs settings (see settings.py).
"""
import functools
import json
import logging
from datetime import datetime, timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.db.models import Q

from . import credentials, merkle

logger = logging.getLogger(__name__)
ARTIFACT = Path(__file__).resolve().parent / 'contracts' / 'NitiNidhiRegistry.json'
# Anvil's (and Hardhat's) first test account. Its key is published, so it is used only on a local chain (id 31337).
ANVIL_TEST_KEY = '0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80'
LOCAL_CHAIN_ID = 31337
REASON_REVOKED = b'revoked'.ljust(32, b'\0')


class ChainUnavailable(Exception):
    """The node could not be reached, or a transaction did not go through."""


@functools.lru_cache(maxsize=1)
def artifact():
    return json.loads(ARTIFACT.read_text(encoding='utf-8'))


def _private_key(chain_id):
    if settings.CHAIN_PRIVATE_KEY:
        return settings.CHAIN_PRIVATE_KEY
    if chain_id == LOCAL_CHAIN_ID:
        return ANVIL_TEST_KEY
    raise ChainUnavailable('CHAIN_PRIVATE_KEY is not set for this network')


def _b32(h):
    return bytes.fromhex(h[2:] if h.startswith('0x') else h)


def _hex(b):
    return '0x' + bytes(b).hex()


class Chain:
    """The deployed registry on one network. Every failure comes out as ChainUnavailable."""

    def __init__(self, rpc_url, chain_id, address, explorer='', timeout=8):
        from web3 import Web3
        self.w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={'timeout': timeout}))
        self.chain_id = int(chain_id)
        self.address = Web3.to_checksum_address(address)
        self.explorer = (explorer or '').rstrip('/')
        self.contract = self.w3.eth.contract(address=self.address, abi=artifact()['abi'])
        self._account = None

    @property
    def account(self):
        if self._account is None:
            from eth_account import Account
            self._account = Account.from_key(_private_key(self.chain_id))
        return self._account

    @staticmethod
    def _guard(run):
        try:
            return run()
        except ChainUnavailable:
            raise
        except Exception as exc:  # connection refused, timeout, revert, ...
            raise ChainUnavailable(str(exc)[:300]) from exc

    def _send(self, call):
        acct = self.account
        tx = call.build_transaction({
            'from': acct.address, 'chainId': self.chain_id,
            'nonce': self.w3.eth.get_transaction_count(acct.address, 'pending'),
        })
        signed = acct.sign_transaction(tx)
        tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=120)
        if receipt.status != 1:
            raise ChainUnavailable('the transaction was rejected')
        block = self.w3.eth.get_block(receipt.blockNumber)
        return {'tx': _hex(tx_hash), 'block': int(receipt.blockNumber), 'timestamp': int(block.timestamp)}

    def anchor(self, root, count):
        return self._guard(lambda: self._send(self.contract.functions.anchor(_b32(root), int(count))))

    def revoke(self, leaf, code=REASON_REVOKED):
        return self._guard(lambda: self._send(self.contract.functions.revoke(_b32(leaf), code)))

    def anchored_at(self, root):
        return self._guard(lambda: int(self.contract.functions.anchoredAt(_b32(root)).call()))

    def is_revoked(self, leaf):
        return self._guard(lambda: bool(self.contract.functions.isRevoked(_b32(leaf)).call()))

    def check(self, proof, root, leaf):
        """(included, recorded at, revoked) in one read: the contract checks the Merkle proof against its own record."""
        def run():
            included, recorded, revoked = self.contract.functions.check([_b32(x) for x in proof], _b32(root), _b32(leaf)).call()
            return bool(included), int(recorded), bool(revoked)
        return self._guard(run)


def deploy(rpc_url=None, chain_id=None):
    """Deploy a new registry; returns (address, tx hash). Used by `manage.py chain_setup`."""
    from web3 import Web3
    rpc_url = rpc_url or settings.CHAIN_RPC_URL
    chain_id = int(chain_id or settings.CHAIN_ID)
    w3 = Web3(Web3.HTTPProvider(rpc_url, request_kwargs={'timeout': 15}))
    if not w3.is_connected():
        raise ChainUnavailable(f'No blockchain node at {rpc_url}')
    if w3.eth.chain_id != chain_id:
        raise ChainUnavailable(f'The node at {rpc_url} is chain {w3.eth.chain_id}, settings say {chain_id}')
    from eth_account import Account
    acct = Account.from_key(_private_key(chain_id))
    art = artifact()
    tx = w3.eth.contract(abi=art['abi'], bytecode=art['bytecode']).constructor().build_transaction({
        'from': acct.address, 'chainId': chain_id, 'nonce': w3.eth.get_transaction_count(acct.address, 'pending')})
    tx_hash = w3.eth.send_raw_transaction(acct.sign_transaction(tx).raw_transaction)
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=180)
    if receipt.status != 1:
        raise ChainUnavailable('Deploying the contract failed')
    return receipt.contractAddress, _hex(tx_hash)


def get_chain(timeout=8):
    """The registry in use (the newest active deployment for settings.CHAIN_ID), or None before chain_setup."""
    from .models import ChainDeployment
    dep = ChainDeployment.objects.filter(active=True, chain_id=settings.CHAIN_ID).first()
    if not dep:
        return None
    return Chain(settings.CHAIN_RPC_URL, dep.chain_id, dep.address, settings.CHAIN_EXPLORER_URL, timeout=timeout)


def _deployment(chain):
    from .models import ChainDeployment
    dep, _ = ChainDeployment.objects.get_or_create(
        chain_id=chain.chain_id, address=chain.address, defaults={'rpc_url': settings.CHAIN_RPC_URL})
    return dep


def _when(timestamp):
    return datetime.fromtimestamp(int(timestamp), tz=dt_timezone.utc)


def anchor_pending(limit=None):
    """The `anchor` job: record new certificates, re-record batches a reset chain lost, send revocations."""
    from .documents import ensure_credential
    from .models import ChainBatch, IssuedDocument
    chain = get_chain()
    if chain is None:
        return {'skipped': 'no contract deployed yet (run manage.py chain_setup)'}
    dep = _deployment(chain)
    limit = limit or settings.CHAIN_ANCHOR_BATCH
    stats = {'anchored': 0, 'reanchored': 0, 'revoked': 0, 'upgraded': 0}
    try:
        # a local chain that was wiped no longer knows our batches: record them again
        for batch in dep.batches.all()[:50]:
            if not chain.anchored_at(batch.root):
                res = chain.anchor(batch.root, batch.count)
                batch.tx_hash, batch.block_number, batch.anchored_at = res['tx'], res['block'], _when(res['timestamp'])
                batch.save(update_fields=['tx_hash', 'block_number', 'anchored_at'])
                stats['reanchored'] += 1

        pending = []
        # (a plain exclude() would also drop rows without the key: in SQL, NULL = x is not false)
        todo = IssuedDocument.objects.filter(Q(metadata__chain__isnull=True) | ~Q(metadata__chain__contract=dep.address))
        for doc in todo.order_by('issued_at')[:limit * 2]:
            upgraded = ensure_credential(doc)
            if upgraded is None:
                continue  # its stored facts no longer match its hash: never put a tampered record on chain
            stats['upgraded'] += int(upgraded)
            pending.append(doc)
            if len(pending) >= limit:
                break
        if pending:
            leaves = [merkle.leaf(d.metadata['credential_hash'], d.metadata['pdf_sha256']) for d in pending]
            root, proofs = merkle.build(leaves)
            res = chain.anchor(root, len(leaves))
            batch = ChainBatch.objects.create(deployment=dep, root=root, count=len(leaves), tx_hash=res['tx'],
                                              block_number=res['block'], anchored_at=_when(res['timestamp']))
            for i, doc in enumerate(pending):
                doc.metadata = {**doc.metadata, 'chain': {
                    'chain_id': dep.chain_id, 'contract': dep.address, 'batch': batch.pk,
                    'root': root, 'leaf': leaves[i], 'proof': proofs[i], 'index': i}}
                doc.save(update_fields=['metadata'])
            stats['anchored'] = len(pending)

        for doc in IssuedDocument.objects.filter(status='revoked', metadata__chain__contract=dep.address):
            info = doc.metadata.get('chain') or {}
            if info.get('revoke_tx'):
                continue
            tx = chain.revoke(info['leaf'])['tx'] if not chain.is_revoked(info['leaf']) else 'already'
            doc.metadata = {**doc.metadata, 'chain': {**info, 'revoke_tx': tx}}
            doc.save(update_fields=['metadata'])
            stats['revoked'] += 1
    except ChainUnavailable as exc:
        logger.warning('Blockchain not reachable: %s', exc)
        stats.update(error='chain unavailable', detail=str(exc)[:200])
    return stats


# ------------------------------------------------------------------ what the verify page shows
def _check(key, label, ok, detail=''):
    return {'key': key, 'label': label, 'ok': ok, 'detail': detail}


# a person scanning a QR code is waiting: the chain gets a few seconds, then the page says it could not check
VERIFY_TIMEOUT_S = 4


def verification_checks(doc, now=None):
    """(checks, blockchain info or None). ok is True (passed), False (failed) or None (could not be checked yet)."""
    from django.utils import timezone
    from .documents import facts_unchanged, is_authentic
    from .models import ChainBatch
    now = now or timezone.now()
    meta = doc.metadata or {}
    cred = meta.get('credential')
    signed = is_authentic(doc)
    checks = [_check('signature', 'Signed by the issuing office', signed,
                     'The issuer’s digital signature matches these details.' if signed
                     else 'The signature does not match: the details were changed or it was not issued here.')]

    info = meta.get('chain') or {}
    chain_info = None
    leaf_ok = None
    if info.get('root'):
        expected_leaf = merkle.leaf(credentials.credential_hash(cred), meta.get('pdf_sha256', '')) if cred else None
        leaf_ok = bool(expected_leaf == info.get('leaf') and merkle.verify(info.get('proof') or [], info['root'], info['leaf']))
        checks.append(_check('in_batch', 'Part of a recorded batch', leaf_ok,
                             f"Its fingerprint proves into batch {info['root'][:12]}…" if leaf_ok
                             else 'Its fingerprint does not match the recorded batch.'))
    else:
        checks.append(_check('in_batch', 'Part of a recorded batch', None, 'Waiting for the next batch (a few minutes after issue).'))

    chain = get_chain(timeout=VERIFY_TIMEOUT_S) if info.get('root') else None
    revoked_on_chain = None
    if not info.get('root'):
        checks.append(_check('blockchain', 'Recorded on the blockchain', None, 'Not recorded yet: certificates are recorded every few minutes.'))
    elif chain is None or chain.address != info.get('contract'):
        checks.append(_check('blockchain', 'Recorded on the blockchain', None,
                             'Recorded in an earlier registry; it will be recorded again in the current one.'))
    else:
        try:
            included, at, revoked_on_chain = chain.check(info.get('proof') or [], info['root'], info['leaf'])
            batch = ChainBatch.objects.filter(pk=info.get('batch')).first()
            if included:
                when = _when(at)
                chain_info = {'chain_id': chain.chain_id, 'contract': chain.address, 'root': info['root'],
                              'block': batch.block_number if batch else None, 'tx': batch.tx_hash if batch else None,
                              'recorded_at': when.isoformat(),
                              'explorer_tx': f'{chain.explorer}/tx/{batch.tx_hash}' if chain.explorer and batch else None}
                checks.append(_check('blockchain', 'Recorded on the blockchain', True,
                                     f"Block {chain_info['block']}, {when:%d %b %Y %H:%M} UTC, network {chain.chain_id}."))
            else:
                checks.append(_check('blockchain', 'Recorded on the blockchain', False,
                                     'This batch is not on the blockchain (yet). If this stays, the record is not genuine.'))
        except ChainUnavailable:
            checks.append(_check('blockchain', 'Recorded on the blockchain', None,
                                 'Could not reach the blockchain right now; the other checks still hold.'))

    revoked = doc.status == 'revoked' or bool(revoked_on_chain)
    checks.append(_check('not_revoked', 'Not revoked', not revoked,
                         'The issuing office has not cancelled it.' if not revoked else 'The issuing office cancelled it.'))
    expired = bool(doc.expires_at and doc.expires_at < now)
    checks.append(_check('not_expired', 'Within its validity', not expired,
                         'No expiry date.' if not doc.expires_at
                         else (f'Valid until {doc.expires_at:%d %b %Y}.' if not expired else f'Expired on {doc.expires_at:%d %b %Y}.')))
    if leaf_ok is False:
        checks[0]['ok'] = False  # a recorded fingerprint that no longer matches means the record was changed
    facts_ok = facts_unchanged(doc)
    if not facts_ok:
        checks[0]['ok'] = False
    return checks, chain_info, revoked
