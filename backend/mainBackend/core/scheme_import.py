"""Parse community myScheme PDFs and upsert them as Scheme rows.

Shared by `manage.py import_myscheme` (bulk import) and the scheduler's scheme-sync job.
"""
import hashlib
import re

from django.db import transaction
from pypdf import PdfReader

from .models import Scheme, SchemeDocument
from .scheme_rules import extract_criteria

SECTIONS = [
    ('details', 'Details'),
    ('benefits', 'Benefits'),
    ('eligibility', 'Eligibility'),
    ('exclusions', 'Exclusions'),
    ('application', 'Application Process'),
    ('documents', 'Documents Required'),
    ('faq', 'Frequently Asked Questions'),
    ('sources', 'Sources And References'),
]

STATES = {
    'Andaman and Nicobar Islands', 'Andhra Pradesh', 'Arunachal Pradesh', 'Assam', 'Bihar', 'Chandigarh',
    'Chhattisgarh', 'Dadra and Nagar Haveli and Daman and Diu', 'Delhi', 'Goa', 'Gujarat', 'Haryana',
    'Himachal Pradesh', 'Jammu and Kashmir', 'Jharkhand', 'Karnataka', 'Kerala', 'Ladakh', 'Lakshadweep',
    'Madhya Pradesh', 'Maharashtra', 'Manipur', 'Meghalaya', 'Mizoram', 'Nagaland', 'Odisha', 'Puducherry',
    'Punjab', 'Rajasthan', 'Sikkim', 'Tamil Nadu', 'Telangana', 'Tripura', 'Uttar Pradesh', 'Uttarakhand',
    'West Bengal',
}

# app category -> keywords searched in title + tags + ministry (first match with the best score wins)
CATEGORY_KEYWORDS = {
    'Agriculture': ['agricultur', 'farmer', 'kisan', 'crop', 'irrigation', 'horticulture', 'fisher', 'livestock',
                    'dairy', 'animal husbandry', 'seed', 'fertili', 'krishi', 'soil', 'cattle', 'rural development'],
    'Health': ['health', 'medical', 'hospital', 'ayush', 'nutrition', 'maternal', 'surgery', 'patient', 'disease',
               'ayushman', 'swasthya', 'insurance', 'cancer'],
    'Women': ['women', 'woman', 'girl', 'mahila', 'widow', 'female', 'maternity', 'beti', 'ladli', 'lakshmi'],
    'Education': ['education', 'scholarship', 'student', 'school', 'college', 'university', 'literacy',
                  'fellowship', 'training', 'skill', 'coaching'],
    'Housing': ['housing', 'awas', 'house ', 'shelter', 'urban development', 'home loan', 'sanitation', 'toilet',
                'drinking water', 'swachh'],
    'Business': ['business', 'entrepreneur', 'msme', 'startup', 'loan', 'credit', 'industry', 'enterprise',
                 'self employ', 'commerce', 'finance', 'employment', 'mudra', 'bank', 'pension', 'labour'],
    'Science': ['science', 'technology', 'research', 'innovation', 'space', 'engineering', 'biotechnology'],
    'Sports': ['sport', 'athlete', 'khelo', 'game', 'youth affairs', 'olympic'],
    'Public Safety': ['safety', 'police', 'disaster', 'fire', 'security', 'defence', 'ex-servicem', 'veteran',
                      'army', 'victim', 'crime'],
}

# UTF-8 bytes that were wrongly decoded as cp1252 ("â‚¹" instead of "₹"). Each match is a lead byte plus
# exactly the number of continuation bytes UTF-8 needs, so correct text is never touched.
_CONT = '-¿€‚ƒ„…†‡ˆ‰Š‹ŒŽ'         '‘’“”•–—˜™š›œžŸ'
MOJIBAKE_RE = re.compile(
    f'[Â-ß][{_CONT}]|[à-ï][{_CONT}]{{2}}|[ð-ô][{_CONT}]{{3}}')


def _repair(match):
    seg = match.group(0)
    raw = bytearray()
    for ch in seg:
        try:
            raw += ch.encode('cp1252')
        except UnicodeEncodeError:
            if ord(ch) > 255:
                return seg
            raw.append(ord(ch))  # cp1252 has holes at 0x81/0x8D/0x8F/0x90/0x9D
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return seg


def fix_text(s):
    """Repair text extracted from the myScheme PDFs where UTF-8 was decoded as cp1252."""
    if not s:
        return s
    return MOJIBAKE_RE.sub(_repair, s)


def clean(s):
    s = re.sub(r'[\t​\xa0]', ' ', s or '')
    s = re.sub(r'[ ]+', ' ', s)
    s = re.sub(r'\s*\n\s*', '\n', s)
    return fix_text(s).strip()


def flat(s):
    return re.sub(r'\s+', ' ', clean(s)).strip()


def unwrap(s):
    """PDF line wraps are not paragraph breaks - join them back into sentences."""
    return re.sub(r'\s*\n\s*', ' ', s or '').strip()


def split_camel(s):
    return [w.strip() for w in re.split(r'(?<=[a-z\)0-9])(?=[A-Z])', s) if w.strip()]


def parse_pdf(path):
    reader = PdfReader(str(path))
    text = '\n'.join((p.extract_text() or '') for p in reader.pages)
    text = re.sub(r'[\t​\xa0]', ' ', text)

    flat_all = re.sub(r'\s+', ' ', text)
    title = flat(flat_all.split('Are you sure you want to sign out')[0])
    marker = flat_all.find('Check Eligibility')
    if not title or marker < 0:
        return None
    body = text[text.find('Check Eligibility') + len('Check Eligibility'):] if 'Check Eligibility' in text else flat_all[marker + 17:]

    # header = "<ministry/state><title><tags>" up to the first "Details"
    d = body.find('Details')
    if d < 0:
        return None
    header = re.sub(r'\s+', ' ', body[:d]).strip()
    header = fix_text(header)
    title_fixed = fix_text(title)
    pos = header.find(title_fixed)
    if pos >= 0:
        ministry = header[:pos].strip()
        tags = split_camel(header[pos + len(title_fixed):])
    else:  # title wrapped differently; fall back to splitting off a known state/ministry prefix
        ministry, tags = '', split_camel(header)

    # sections: look for each heading in order
    idx, cursor = {}, d
    for key, heading in SECTIONS:
        j = body.find(heading, cursor)
        if j >= 0:
            idx[key] = j
            cursor = j + len(heading)
    ordered = sorted(idx.items(), key=lambda kv: kv[1])
    sections = {}
    for n, (key, start) in enumerate(ordered):
        heading = dict(SECTIONS)[key]
        end = ordered[n + 1][1] if n + 1 < len(ordered) else len(body)
        sections[key] = clean(body[start + len(heading):end])
    # drop the page-footer boilerplate that follows the last section
    if 'sources' in sections:
        sections['sources'] = sections['sources'][:600]
    sections['faq'] = sections.get('faq', '')[:0]  # FAQ text is too noisy to keep

    return {'title': title_fixed, 'ministry': ministry, 'tags': tags[:12], 'sections': sections}


def pick_category(title, tags, ministry, details):
    hay = f"{title} {' '.join(tags)} {ministry} {details[:300]}".lower()
    best, best_score = 'General', 0
    for cat, words in CATEGORY_KEYWORDS.items():
        score = sum(1 for w in words if w in hay)
        # title/tags weigh more than the body
        score += sum(2 for w in words if w in f"{title} {' '.join(tags)}".lower())
        if score > best_score:
            best, best_score = cat, score
    return best


def split_documents(text):
    items = []
    for chunk in re.split(r'\n+|•|·|;', text):
        for part in split_camel(chunk):
            part = re.sub(r'^(?:\d+[\).]|[-–*])\s*', '', part).strip(' .,:')
            if 3 <= len(part) <= 120 and not part.lower().startswith(('note', 'step')):
                items.append(part)
    seen, out = set(), []
    for it in items:
        if it.lower() not in seen:
            seen.add(it.lower())
            out.append(it)
    return out[:12]


def content_hash(fields):
    """Fingerprint of what a citizen reads; used to spot real changes on re-import."""
    key = '|'.join(str(fields.get(k, '')) for k in ('name', 'eligibility', 'benefits', 'application_process', 'application_deadline'))
    return hashlib.sha1(key.encode('utf-8')).hexdigest()


def fields_from_pdf(path):
    """Return (fields, document_names) for one myScheme PDF, or None if it is not a scheme page."""
    parsed = parse_pdf(path)
    if not parsed or not parsed['sections'].get('details'):
        return None
    s = parsed['sections']
    title, tags, ministry = parsed['title'], parsed['tags'], parsed['ministry']
    is_state = ministry in STATES
    eligibility = s.get('eligibility') or 'Please check the official scheme page for eligibility.'
    fields = dict(
        name=title[:300],
        description=unwrap(s.get('details', ''))[:6000],
        eligibility=unwrap(eligibility)[:4000],
        benefits=unwrap(s.get('benefits', ''))[:4000] or 'See scheme details.',
        exclusions=unwrap(s.get('exclusions', ''))[:3000],
        application_process=unwrap(s.get('application', ''))[:5000],
        department=pick_category(title, tags, ministry, s.get('details', '')),
        ministry=ministry[:300],
        state=ministry if is_state else '',
        scheme_type='state' if is_state else 'central',
        tags=tags,
        criteria=extract_criteria(tags, eligibility, title),
        source='myscheme_community',
        source_url=f"https://www.myscheme.gov.in/schemes/{re.sub(r'[(][0-9]+[)]$', '', path.stem)}",
        verified=False,
        status='active',
    )
    return fields, split_documents(s.get('documents', ''))


def upsert_scheme(source_key, fields, document_names):
    """Create or update an imported scheme. Never touches schemes admins added by hand.

    Returns (result, scheme) where result is 'created' | 'updated' | 'unchanged' | 'skipped'.
    New schemes keep announced_at empty so the scheduler alerts matching citizens about them.
    """
    fields = dict(fields)
    fields['content_hash'] = content_hash(fields)
    with transaction.atomic():
        obj = Scheme.objects.filter(source_key=source_key).first()
        if obj and obj.source == 'manual':
            return 'skipped', obj
        if obj and obj.verified and not fields.get('verified'):
            return 'skipped', obj  # an official checked (maybe corrected) it; an unofficial copy must not overwrite that
        if not obj:
            # the community dataset holds some PDFs twice ("ae" and "ae(1)"); one copy is enough
            twin = Scheme.objects.exclude(source='manual').filter(
                name=fields.get('name', ''), state=fields.get('state', ''), eligibility=fields.get('eligibility', '')).first()
            if twin:
                return 'skipped', twin
        if obj:
            changed = obj.content_hash != fields['content_hash']
            for k, v in fields.items():
                if k == 'verified' and obj.verified:
                    continue  # an official already checked it; don't flip it back
                setattr(obj, k, v)
            obj.save()
            result = 'updated' if changed else 'unchanged'
        else:
            obj = Scheme.objects.create(source_key=source_key, **fields)
            result = 'created'
        if result != 'unchanged':
            obj.required_documents.all().delete()
            SchemeDocument.objects.bulk_create([
                SchemeDocument(scheme=obj, document_name=name[:200], order=i)
                for i, name in enumerate(document_names or [])
            ])
    return result, obj
