"""Issue tamper-evident certificates.

How verification works (no blockchain needed for this level of trust):
  1. We build a canonical JSON of the certificate's facts (type, holder, authority, dates, details).
  2. `doc_hash` = SHA-256 of that JSON  -> stored in IssuedDocument.blockchain_hash (kept as the lookup key).
  3. `signature` = HMAC-SHA256(server secret, doc_hash) -> stored in metadata. Only this server can create it.
  4. The PDF carries a QR code that opens  <PUBLIC_BASE_URL>/api/verify/<doc_hash>/  where anyone can check the
     document is genuine, not revoked and not expired. Editing the PDF text does not help: verification
     re-computes the hash from the stored facts and compares signatures.
Anchoring the hash on a public chain later is a drop-in addition (store the tx id in metadata).
"""
import hashlib
import hmac
import io
import json

import qrcode
from django.conf import settings
from django.core.files.base import ContentFile
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .models import IssuedDocument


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


def is_authentic(doc):
    facts = facts_of(doc)
    recomputed = compute_hash(facts) if facts else None
    return bool(recomputed) and recomputed == doc.blockchain_hash and \
        hmac.compare_digest(sign(doc.blockchain_hash), doc.metadata.get('signature', ''))


def render_pdf(doc, facts, details):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    navy = colors.HexColor('#1E3A8A')

    c.setFillColor(navy)
    c.rect(0, h - 38 * mm, w, 38 * mm, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont('Helvetica-Bold', 20)
    c.drawCentredString(w / 2, h - 18 * mm, 'Niti Nidhi - District Administration')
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
    doc.document_file.save(f"{doc_type}-{doc_hash[2:14]}.pdf", ContentFile(pdf), save=False)
    doc.save()
    return doc
