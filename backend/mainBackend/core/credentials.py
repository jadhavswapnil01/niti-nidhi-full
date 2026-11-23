"""Certificates as W3C Verifiable Credentials 2.0, signed by the issuing office's Ed25519 key.

The proof follows the Data Integrity `eddsa-jcs-2022` cryptosuite:
  hashData  = SHA-256(JCS(proof options)) ‖ SHA-256(JCS(credential without its proof))
  proofValue = 'z' + base58btc(Ed25519 signature over hashData)
JCS (RFC 8785) here is JSON with sorted keys and no spaces; every value we sign is a string, so that is exact.
The public key is published at /api/verify/issuer/ as a Multikey ('z6Mk...'), so anyone holding the credential JSON
can check it without asking this server. The private key lives in settings.ISSUER_KEY_FILE (created on first use,
outside git); losing it means new certificates get a new key, while old ones need the old public key.
"""
import hashlib
import json
import os
from datetime import datetime, timezone as dt_timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from django.conf import settings

CONTEXT = ['https://www.w3.org/ns/credentials/v2']
CRYPTOSUITE = 'eddsa-jcs-2022'
_ALPHABET = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
_ED25519_PUB = b'\xed\x01'  # multicodec prefix of an Ed25519 public key
_keys = {}


def b58encode(data):
    n = int.from_bytes(data, 'big')
    out = ''
    while n:
        n, r = divmod(n, 58)
        out = _ALPHABET[r] + out
    return '1' * (len(data) - len(data.lstrip(b'\0'))) + out


def b58decode(text):
    n = 0
    for ch in text:
        n = n * 58 + _ALPHABET.index(ch)
    body = n.to_bytes((n.bit_length() + 7) // 8, 'big') if n else b''
    return b'\0' * (len(text) - len(text.lstrip('1'))) + body


def jcs(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')


def _private():
    path = Path(settings.ISSUER_KEY_FILE)
    if str(path) in _keys:
        return _keys[str(path)]
    if path.exists():
        key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        key = Ed25519PrivateKey.generate()
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    _keys[str(path)] = key
    return key


def public_multibase():
    raw = _private().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return 'z' + b58encode(_ED25519_PUB + raw)


def _base(base=None):
    return (base or settings.PUBLIC_BASE_URL).rstrip('/')


def issuer_id(base=None):
    return f'{_base(base)}/api/verify/issuer/'


def issuer_document(base=None):
    """The issuer's public key, as a controller document anyone can fetch."""
    me = issuer_id(base)
    return {
        '@context': ['https://www.w3.org/ns/cid/v1'],
        'id': me, 'name': 'NitiNidhi certificate issuer',
        'verificationMethod': [{'id': f'{me}#key-1', 'type': 'Multikey', 'controller': me,
                                'publicKeyMultibase': public_multibase()}],
        'assertionMethod': [f'{me}#key-1'],
    }


def build(doc_hash, facts, pdf_sha256):
    """The credential for a certificate (not signed yet). Holds what is printed on the certificate, nothing more:
    the Aadhaar number only masked."""
    subject = {
        'name': facts['holder'], 'aadhaarMasked': facts['aadhaar_masked'],
        'certificate': facts['type_label'], 'certificateType': facts['type'],
        'details': {str(k): str(v) for k, v in (facts.get('details') or {}).items()},
    }
    cred = {
        '@context': CONTEXT,
        'id': f'urn:nitinidhi:certificate:{doc_hash}',
        'type': ['VerifiableCredential', 'NitiNidhiCertificate'],
        'issuer': {'id': issuer_id(), 'name': facts['authority']},
        'validFrom': f"{facts['issued_on']}T00:00:00Z",
        'credentialSubject': subject,
        'renderedDocument': {'type': 'PDF', 'digestSHA256': pdf_sha256},
        'credentialStatus': {'id': f'{_base()}/api/verify/{doc_hash}/', 'type': 'NitiNidhiRegistryStatus'},
    }
    if facts.get('expires_on'):
        cred['validUntil'] = f"{facts['expires_on']}T23:59:59Z"
    return cred


def _unsecured(cred):
    return {k: v for k, v in cred.items() if k != 'proof'}


def credential_hash(cred):
    """SHA-256 of the credential without its proof: what goes into the Merkle leaf."""
    return hashlib.sha256(jcs(_unsecured(cred))).hexdigest()


def _hash_data(unsecured, options):
    return hashlib.sha256(jcs(options)).digest() + hashlib.sha256(jcs(unsecured)).digest()


def sign(cred):
    unsecured = _unsecured(cred)
    options = {
        'type': 'DataIntegrityProof', 'cryptosuite': CRYPTOSUITE,
        'created': datetime.now(dt_timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'verificationMethod': f'{issuer_id()}#key-1', 'proofPurpose': 'assertionMethod',
        '@context': unsecured['@context'],
    }
    signature = _private().sign(_hash_data(unsecured, options))
    proof = {k: v for k, v in options.items() if k != '@context'}
    proof['proofValue'] = 'z' + b58encode(signature)
    return {**unsecured, 'proof': proof}


def verify(cred, key_multibase=None):
    """True when the proof was made by this issuer's key (or key_multibase) over exactly this credential."""
    try:
        proof = dict(cred['proof'])
        value = proof.pop('proofValue')
        if proof.get('cryptosuite') != CRYPTOSUITE or not value.startswith('z'):
            return False
        unsecured = _unsecured(cred)
        options = {**proof, '@context': unsecured['@context']}
        raw = b58decode((key_multibase or public_multibase())[1:])
        if raw[:2] != _ED25519_PUB:
            return False
        Ed25519PublicKey.from_public_bytes(raw[2:]).verify(b58decode(value[1:]), _hash_data(unsecured, options))
        return True
    except (InvalidSignature, KeyError, ValueError, TypeError, AttributeError):
        return False
