"""Issue tamper-evident certificates.

  1. A canonical JSON of the certificate's facts (type, holder, authority, dates, details) is hashed (SHA-256):
     `doc_hash`, stored in IssuedDocument.blockchain_hash and used as the lookup key (the QR link).
  2. The PDF is drawn (with a QR code to <PUBLIC_BASE_URL>/api/verify/<doc_hash>/) and its SHA-256 kept.
  3. A W3C Verifiable Credential with the same facts and the PDF's hash is signed with the issuer's Ed25519 key
     (core/credentials.py): anyone with the public key can check it.
  4. Within minutes the `anchor` job records it in a Merkle batch on the blockchain (core/chain.py).
Certificates issued before step 3 existed carry an HMAC signature only; ensure_credential() signs and anchors them.
"""
import hashlib
import hmac
import io
import json
from pathlib import Path

import qrcode
from django.conf import settings
from django.core.files.base import ContentFile
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from . import credentials
from .models import IssuedDocument

LOGO = Path(__file__).resolve().parent / 'static' / 'core' / 'logo.png'


def _canonical(facts):
    return json.dumps(facts, sort_keys=True, separators=(',', ':'), default=str)


def compute_hash(facts):
    return '0x' + hashlib.sha256(_canonical(facts).encode()).hexdigest()


def sign(doc_hash):
    return hmac.new(settings.SECRET_KEY.encode(), doc_hash.encode(), hashlib.sha256).hexdigest()


def verify_url(doc_hash):
    return f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/verify/{doc_hash}/"


def facts_of(doc):
    """The exact facts that were hashed at issue time."""
    f = dict(doc.metadata.get('facts') or {})
    return f


def facts_unchanged(doc):
    facts = facts_of(doc)
    return bool(facts) and compute_hash(facts) == doc.blockchain_hash


def is_authentic(doc):
    """The stored facts still give the certificate's hash, and the issuer's signature holds: the Ed25519 credential
    (which must be about these same facts), or for older certificates the server's HMAC."""
    if not facts_unchanged(doc):
        return False
    cred = doc.metadata.get('credential')
    if cred:
        facts = facts_of(doc)
        subject = cred.get('credentialSubject') or {}
        return (credentials.verify(cred) and cred.get('id', '').endswith(doc.blockchain_hash)
                and subject.get('name') == facts.get('holder') and subject.get('certificateType') == facts.get('type'))
    return hmac.compare_digest(sign(doc.blockchain_hash), doc.metadata.get('signature', ''))


def _sha256_file(field_file):
    digest = hashlib.sha256()
    with field_file.open('rb') as fh:
        for chunk in iter(lambda: fh.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _with_credential(meta, doc_hash, facts, pdf_sha256):
    cred = credentials.sign(credentials.build(doc_hash, facts, pdf_sha256))
    return {**meta, 'credential': cred, 'credential_hash': credentials.credential_hash(cred), 'pdf_sha256': pdf_sha256}


def ensure_credential(doc):
    """Give an older certificate its signed credential and PDF hash (saved). True when it was upgraded, False when it
    already had them, None when its stored facts no longer match its hash (it is then left alone)."""
    meta = doc.metadata or {}
    if meta.get('credential') and meta.get('credential_hash') and meta.get('pdf_sha256'):
        return False
    if not facts_unchanged(doc):
        return None
    pdf_sha256 = meta.get('pdf_sha256') or (_sha256_file(doc.document_file) if doc.document_file else '0' * 64)
    doc.metadata = _with_credential(meta, doc.blockchain_hash, facts_of(doc), pdf_sha256)
    doc.save(update_fields=['metadata'])
    return True


def render_pdf(doc, facts, details):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    navy = colors.HexColor('#1E3A8A')

    c.setFillColor(navy)
    c.rect(0, h - 38 * mm, w, 38 * mm, fill=1, stroke=0)
    if LOGO.exists():
        c.drawImage(ImageReader(str(LOGO)), 14 * mm, h - 31 * mm, 24 * mm, 24 * mm, mask='auto')
    c.setFillColor(colors.white)
    c.setFont('Helvetica-Bold', 20)
    c.drawCentredString(w / 2, h - 18 * mm, 'NitiNidhi - District Administration')
    c.setFont('Helvetica', 11)
    c.drawCentredString(w / 2, h - 27 * mm, f"Issued by {facts['authority']}")

    c.setFillColor(colors.black)
    c.setFont('Helvetica-Bold', 22)
    c.drawCentredString(w / 2, h - 60 * mm, facts['type_label'].upper())
    c.setStrokeColor(navy)
    c.line(30 * mm, h - 65 * mm, w - 30 * mm, h - 65 * mm)

    y = h - 82 * mm
    rows = [('Issued to', facts['holder']), ('Aadhaar (masked)', facts['aadhaar_masked']),
            ('Issued on', facts['issued_on'])]
    if facts.get('expires_on'):
        rows.append(('Valid until', facts['expires_on']))
    rows += [(k.replace('_', ' ').title(), str(v)) for k, v in details.items()]
    for label, value in rows[:14]:
        c.setFont('Helvetica', 10)
        c.setFillColor(colors.HexColor('#6B7280'))
        c.drawString(30 * mm, y, label)
        c.setFont('Helvetica-Bold', 12)
        c.setFillColor(colors.black)
        c.drawString(75 * mm, y, value[:70])
        y -= 9 * mm

    qr = qrcode.make(verify_url(doc.blockchain_hash))
    qbuf = io.BytesIO()
    qr.save(qbuf, format='PNG')
    qbuf.seek(0)
    c.drawImage(ImageReader(qbuf), w - 70 * mm, 28 * mm, 40 * mm, 40 * mm)
    c.setFont('Helvetica', 8)
    c.setFillColor(colors.HexColor('#6B7280'))
    c.drawString(30 * mm, 60 * mm, 'Scan the QR code to verify this document is genuine.')
    c.drawString(30 * mm, 54 * mm, f"Document ID: {doc.blockchain_hash[:34]}...")
    c.drawString(30 * mm, 48 * mm, 'This certificate is digitally signed. Any change to its contents makes verification fail.')
    c.drawString(30 * mm, 42 * mm, 'Its fingerprint is recorded on a blockchain within minutes of issue (no personal details).')
    c.showPage()
    c.save()
    return buf.getvalue()


def issue_document(*, doc_type, citizen, issued_by, authority, holder_name, aadhaar, details=None, expires_at=None):
    from django.utils import timezone
    from .serializers import mask_aadhaar

    labels = dict(IssuedDocument.DOCUMENT_TYPE_CHOICES)
    now = timezone.now()
    facts = {
        'type': doc_type, 'type_label': labels[doc_type], 'holder': holder_name,
        'holder_id': str(citizen.pk), 'aadhaar_masked': mask_aadhaar(aadhaar),
        'authority': authority.panchayat_name or authority.name, 'authority_id': str(authority.pk),
        'issued_on': now.date().isoformat(), 'expires_on': expires_at.date().isoformat() if expires_at else None,
        'nonce': hashlib.sha1(f"{citizen.pk}{now.timestamp()}".encode()).hexdigest()[:12],
        'details': details or {},
    }
    doc_hash = compute_hash(facts)
    doc = IssuedDocument(
        document_type=doc_type, citizen=citizen, citizen_name=holder_name, citizen_aadhaar=aadhaar,
        blockchain_hash=doc_hash, issued_by=issued_by, issuing_authority=authority, expires_at=expires_at,
        metadata={'facts': facts, 'signature': sign(doc_hash), 'verify_url': verify_url(doc_hash)},
    )
    pdf = render_pdf(doc, facts, details or {})
    doc.metadata = _with_credential(doc.metadata, doc_hash, facts, hashlib.sha256(pdf).hexdigest())
    doc.document_file.save(f"{doc_type}-{doc_hash[2:14]}.pdf", ContentFile(pdf), save=False)
    doc.save()
    return doc
