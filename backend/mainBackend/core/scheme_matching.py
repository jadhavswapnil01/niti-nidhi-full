"""Rank schemes for a citizen profile (used by the app's 'for you' list, eligibility check and alerts)."""
import re
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from .scheme_rules import check_scheme

NEW_FOR_DAYS = 14


_LEAD_IN = re.compile(
    r'^\s*(?:benefits?\s+(?:of|under)\s+the\s+scheme\s*:?|benefits?\s*:|the\s+scheme\s+(?:targets\s+to\s+provide|envisages|provides|offers)'
    r'\s+(?:the\s+)?following\s+benefits?\s*:?|this\s+scheme\s+provides\s+the\s+following\s+benefits?\s*:?|under\s+this\s+scheme,?)\s*'
    r'(?:\(?[1i]\)|1\.)?\s*', re.IGNORECASE)


def benefit_summary(text, limit=220):
    """A one-glance summary of a scheme's benefit text for lists: drops boilerplate openings, squashes spaces."""
    text = ' '.join(str(text or '').split())
    text = _LEAD_IN.sub('', text, count=1)
    text = re.sub(r'^\(?1[.)]\s+', '', text)  # a list that starts right away: "1) Back ended subsidies..."
    # glued words from scraped pages: "SchemeTo supplement", "benefits:The"
    text = re.sub(r'(?<=[a-z][.:])(?=[A-Z₹])|(?<=[a-z])(?=[A-Z][a-z])', ' ', text)
    text = re.sub(r'(?<=[a-z.,;])(?=\d{1,2}\)\s?[A-Za-z])', ' ', text)  # "produce2) Better" -> "produce 2) Better"
    return text[:limit].rstrip() + ('...' if len(text) > limit else '')


def schemes_for_state(qs, state):
    """Central schemes plus the citizen's own state's schemes."""
    return qs.filter(Q(state='') | Q(state__iexact=state)) if state else qs.filter(state='')


def evaluate(scheme, profile):
    """Returns (verdict, reasons, matched_count)."""
    verdict, reasons = check_scheme(scheme.criteria, profile)
    return verdict, reasons, sum(1 for r in reasons if r['ok'] is True)


# Which areas of schemes usually fit a person's work. The rules extracted from scheme texts cannot see things like
# "for Ph.D. scholars", so without this a farmer's list could open with a women-scientist fellowship.
OCCUPATION_AREAS = {
    'farmer': {'Agriculture'}, 'fisher': {'Agriculture'}, 'student': {'Education', 'Science', 'Sports'},
    'entrepreneur': {'Business'}, 'artisan': {'Business'}, 'worker': {'Business', 'General'},
    'unemployed': {'Business', 'General'}, 'homemaker': {'Women', 'General'}, 'retired': {'General', 'Health'},
}
SPECIALIST_AREAS = {'Science', 'Sports'}


def affinity(scheme, profile):
    """+1 for areas that fit the person's work, -1 for specialist areas that do not, 0 otherwise."""
    occupation = (profile.get('occupation') or '').lower()
    areas = OCCUPATION_AREAS.get(occupation, set())
    if scheme.department in areas:
        return 1
    if scheme.department in SPECIALIST_AREAS and occupation:
        return -1
    return 0


def rank_schemes(profile, qs, limit=50, saved_ids=frozenset()):
    new_since = timezone.now() - timedelta(days=NEW_FOR_DAYS)
    results = []
    for sch in qs:
        verdict, reasons, matched = evaluate(sch, profile)
        if verdict == 'not_eligible':
            continue
        results.append({
            'id': str(sch.id), 'name': sch.name, 'department': sch.department, 'ministry': sch.ministry,
            'state': sch.state, 'benefits': benefit_summary(sch.benefits or sch.description, 300), 'verified': sch.verified,
            'source_url': sch.source_url, 'application_deadline': sch.application_deadline,
            'is_new': not sch.bulk_imported and sch.created_at >= new_since, 'is_saved': sch.id in saved_ids,
            'status': verdict, 'matched': matched, 'reasons': reasons, '_fit': affinity(sch, profile),
            'required_documents': [d.document_name for d in sch.required_documents.all()],
        })
    order = {'eligible': 0, 'maybe': 1}
    # schemes that actually match something about the person come first (those in areas that fit their work
    # before others), then generic ones; specialist areas that do not fit go last
    results.sort(key=lambda r: (r['_fit'] < 0, order[r['status']], -(r['matched'] + r['_fit']), not r['is_new'], r['name']))
    for r in results:
        r.pop('_fit')
    return len(results), results[:limit]


def is_worth_alerting(scheme, profile):
    """Only alert when the scheme really points at this person - never for 'everyone' schemes or bare maybes."""
    if scheme.state and (profile.get('state') or '').lower() != scheme.state.lower():
        return False, 0, None
    verdict, _, matched = evaluate(scheme, profile)
    if verdict == 'not_eligible' or matched == 0:
        return False, matched, verdict
    return True, matched, verdict
