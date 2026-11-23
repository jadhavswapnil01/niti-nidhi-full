"""Pull new schemes from the configured SchemeFeed sources.

Two kinds of source are supported:

* hf_dataset - the community myScheme PDF dump on Hugging Face. We remember the dataset's last commit and
               only download PDFs that we have never imported, so a quiet run costs one small HTTP request.
* rss        - official press-release feeds (PIB, Maharashtra DGIPR) and reputable news outlets. Items that look
               like a scheme announcement become SchemeLead rows for officials to review; they never reach
               citizens directly.
* json       - any URL that returns a JSON list of schemes (or {"results"/"records"/"data"/"schemes": [...]}).
               Meant for official feeds your team gets access to (a department's open-data feed, a
               data.gov.in resource with your API key, an API Setu endpoint, ...). Field names are matched
               loosely (name/title/scheme_name, eligibility, benefits, ...).

We deliberately do NOT scrape myscheme.gov.in's private search API: it is protected by a key embedded in
their website, and using it without permission would be circumventing their access control.
"""
import logging
import re
import time
from pathlib import Path

import requests
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.utils.text import slugify

from .scheme_import import STATES, fields_from_pdf, pick_category, upsert_scheme
from .scheme_rules import extract_criteria

logger = logging.getLogger(__name__)
RAW_DIR = Path(settings.BASE_DIR) / 'seed_data' / 'raw'
MAX_NEW_FILES_PER_RUN = 200
MAX_FEED_ITEMS = 2000


# ------------------------------------------------------------------ Hugging Face community dataset
def _hf_api():
    from huggingface_hub import HfApi  # imported lazily: optional dependency for json-only setups
    return HfApi()


def sync_hf_dataset(feed):
    from .models import Scheme

    api = _hf_api()
    info = api.dataset_info(feed.url)
    if info.sha and info.sha == feed.state.get('repo_sha'):
        return {'checked': 0, 'created': 0, 'updated': 0, 'note': 'dataset unchanged since last run'}

    files = [f for f in api.list_repo_files(feed.url, repo_type='dataset')
             if f.startswith('text_data/') and f.endswith('.pdf') and ' copy' not in f]
    known = set(Scheme.objects.exclude(source_key=None).values_list('source_key', flat=True))
    skipped_before = set(feed.state.get('unparseable', []))
    todo = [f for f in files if Path(f).stem not in known and Path(f).stem not in skipped_before]

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    stats = {'checked': len(todo[:MAX_NEW_FILES_PER_RUN]), 'created': 0, 'updated': 0, 'failed': 0}
    unparseable = set(skipped_before)
    created_ids = []
    for path in todo[:MAX_NEW_FILES_PER_RUN]:
        dest = RAW_DIR / Path(path).name
        try:
            if not dest.exists():
                url = f"https://huggingface.co/datasets/{feed.url}/resolve/main/{requests.utils.quote(path)}"
                r = requests.get(url, timeout=60)
                r.raise_for_status()
                dest.write_bytes(r.content)
            parsed = fields_from_pdf(dest)
            if not parsed:
                unparseable.add(dest.stem)
                continue
            fields, docs = parsed
            fields['verified'] = feed.trusted
            result, obj = upsert_scheme(dest.stem, fields, docs)
            if result in stats:
                stats[result] += 1
            if result == 'created':
                created_ids.append(str(obj.pk))
        except Exception as exc:
            stats['failed'] += 1
            logger.warning('HF sync: %s failed: %s', path, exc)

    feed.state = {**feed.state, 'unparseable': sorted(unparseable)}
    # only remember the commit once everything in it has been processed
    if len(todo) <= MAX_NEW_FILES_PER_RUN and not stats['failed']:
        feed.state['repo_sha'] = info.sha
    stats['remaining'] = max(len(todo) - MAX_NEW_FILES_PER_RUN, 0)
    stats['created_ids'] = created_ids
    return stats


# ------------------------------------------------------------------ generic JSON feed
def _first(item, *keys, default=''):
    for k in keys:
        v = item.get(k)
        if v not in (None, '', []):
            return v
    return default


def _as_text(v):
    if isinstance(v, (list, tuple)):
        return '\n'.join(str(x) for x in v if x)
    return str(v or '').strip()


def _parse_deadline(v):
    if not v:
        return None
    s = str(v)
    dt = parse_datetime(s)
    if dt:
        return dt if timezone.is_aware(dt) else timezone.make_aware(dt)
    d = parse_date(s[:10])
    if d:
        return timezone.make_aware(timezone.datetime(d.year, d.month, d.day, 23, 59))
    return None


def map_feed_item(item, trusted):
    """Turn one loosely-structured JSON record into (source_id, fields, documents)."""
    name = _as_text(_first(item, 'name', 'title', 'scheme_name', 'schemeName'))
    if not name:
        return None
    eligibility = _as_text(_first(item, 'eligibility', 'eligibility_criteria', 'eligibilityCriteria',
                                  default='Please check the official scheme page for eligibility.'))
    ministry = _as_text(_first(item, 'ministry', 'nodal_ministry', 'department_name', 'nodalMinistryName', 'department'))
    state = _as_text(_first(item, 'state', 'state_name'))
    state = state if state in STATES else ''
    tags = item.get('tags') if isinstance(item.get('tags'), list) else []
    description = _as_text(_first(item, 'description', 'details', 'objective', 'brief', 'briefDescription'))
    docs = item.get('documents') or item.get('documents_required') or item.get('documentsRequired') or []
    if isinstance(docs, str):
        docs = [d.strip() for d in re.split(r'\n|;|•', docs) if d.strip()]
    category = _as_text(item.get('category'))
    if category not in ('Agriculture', 'Health', 'Business', 'Education', 'Women', 'Housing', 'Science',
                        'Sports', 'Public Safety'):
        category = pick_category(name, tags, ministry, description)
    fields = dict(
        name=name[:300],
        description=description[:6000] or name,
        eligibility=eligibility[:4000],
        benefits=_as_text(_first(item, 'benefits', 'benefit', default='See scheme details.'))[:4000],
        exclusions=_as_text(item.get('exclusions'))[:3000],
        application_process=_as_text(_first(item, 'application_process', 'how_to_apply', 'applicationProcess'))[:5000],
        department=category,
        ministry=ministry[:300],
        state=state,
        scheme_type='state' if state else 'central',
        tags=[str(t)[:60] for t in tags][:12],
        criteria=item.get('criteria') if isinstance(item.get('criteria'), dict) else extract_criteria(tags, eligibility, name),
        source='feed',
        source_url=_as_text(_first(item, 'url', 'source_url', 'link', 'official_link'))[:500],
        application_deadline=_parse_deadline(_first(item, 'application_deadline', 'deadline', 'last_date', 'lastDate')),
        verified=trusted,
        status='active',
    )
    source_id = _as_text(_first(item, 'id', 'slug', 'scheme_id', 'schemeId')) or slugify(name)[:120]
    return source_id, fields, [str(d)[:200] for d in docs][:15]


def sync_json_feed(feed):
    resp = requests.get(feed.url, headers={'Accept': 'application/json', **(feed.headers or {})}, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, dict):
        data = next((data[k] for k in ('results', 'records', 'data', 'schemes', 'items') if isinstance(data.get(k), list)), [])
    if not isinstance(data, list):
        raise ValueError('Feed did not return a list of schemes')

    stats = {'checked': 0, 'created': 0, 'updated': 0, 'unchanged': 0, 'skipped': 0, 'failed': 0}
    created_ids = []
    for item in data[:MAX_FEED_ITEMS]:
        if not isinstance(item, dict):
            continue
        stats['checked'] += 1
        try:
            mapped = map_feed_item(item, feed.trusted)
            if not mapped:
                stats['skipped'] += 1
                continue
            source_id, fields, docs = mapped
            result, obj = upsert_scheme(f"feed-{str(feed.pk)[:8]}-{source_id}"[:200], fields, docs)
            stats[result] += 1
            if result == 'created':
                created_ids.append(str(obj.pk))
        except Exception as exc:
            stats['failed'] += 1
            logger.warning('JSON feed %s item failed: %s', feed.name, exc)
    stats['created_ids'] = created_ids
    return stats


# ------------------------------------------------------------------ RSS / Atom (official press releases, news)
USER_AGENT = 'NitiNidhi-SchemeWatch/1.0 (district citizen-services portal; polite RSS reader)'

# words that mark a headline as a possible scheme announcement, in English, Hindi and Marathi
STRONG_TERMS = [
    'scheme', 'yojana', 'yojna', 'subsidy', 'scholarship', 'pension', 'stipend', 'financial assistance',
    'loan waiver', 'welfare programme', 'welfare program', 'insurance cover', 'direct benefit transfer',
    'योजना', 'अनुदान', 'छात्रवृत्ति', 'शिष्यवृत्ती', 'पेंशन', 'अर्थसहाय्य',
]
# "campaign"-type words are often administrative drives, so they only count together with an action word
WEAK_TERMS = ['abhiyan', 'mission', 'अभियान', 'मिशन']
ACTION_TERMS = ['launch', 'approve', 'announce', 'rolls out', 'introduce', 'notif', 'extend', 'sanction',
                'शुभारंभ', 'घोषणा', 'मंजूरी', 'मान्यता', 'सुरू']
MIN_LEAD_SCORE = 3
_robots_cache = {}


def _allowed_by_robots(url):
    """Respect robots.txt. 4xx (no robots file) means allowed; network/5xx errors mean 'try again later'."""
    from urllib.parse import urlsplit
    from urllib.robotparser import RobotFileParser
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    if base not in _robots_cache:
        try:
            r = requests.get(base + '/robots.txt', headers={'User-Agent': USER_AGENT}, timeout=15)
        except requests.RequestException as exc:
            raise RuntimeError(f'could not read robots.txt: {exc}') from exc
        if 400 <= r.status_code < 500:
            _robots_cache[base] = None  # no robots.txt -> everything allowed
        elif r.status_code == 200:
            rp = RobotFileParser()
            rp.parse(r.text.splitlines())
            _robots_cache[base] = rp
        else:
            raise RuntimeError(f'robots.txt returned HTTP {r.status_code}')
    rp = _robots_cache[base]
    return True if rp is None else rp.can_fetch(USER_AGENT, url)


def _strip_html(text):
    import html as _html
    return re.sub(r'\s+', ' ', _html.unescape(re.sub(r'<[^>]+>', ' ', text or ''))).strip()


def _parse_when(value):
    from email.utils import parsedate_to_datetime
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        dt = parse_datetime(value.strip())
    if dt and timezone.is_naive(dt):
        dt = timezone.make_aware(dt)
    return dt


def parse_feed(xml_bytes):
    """Return [{title, link, summary, published}] for RSS 2.0 or Atom."""
    import xml.etree.ElementTree as ET
    root = ET.fromstring(xml_bytes)
    items = []
    for it in root.iter('item'):
        items.append({'title': (it.findtext('title') or '').strip(),
                      'link': (it.findtext('link') or it.findtext('guid') or '').strip(),
                      'summary': _strip_html(it.findtext('description') or ''),
                      'published': _parse_when(it.findtext('pubDate'))})
    atom = '{http://www.w3.org/2005/Atom}'
    for e in root.iter(f'{atom}entry'):
        link_el = e.find(f'{atom}link')
        items.append({'title': (e.findtext(f'{atom}title') or '').strip(),
                      'link': (link_el.get('href') if link_el is not None else '') or '',
                      'summary': _strip_html(e.findtext(f'{atom}summary') or e.findtext(f'{atom}content') or ''),
                      'published': _parse_when(e.findtext(f'{atom}published') or e.findtext(f'{atom}updated'))})
    return [i for i in items if i['title'] and i['link'].startswith('http')]


def score_item(title, summary, extra_terms=()):
    t, s = title.lower(), summary.lower()
    hits, score = [], 0
    for term in list(STRONG_TERMS) + [x.lower() for x in extra_terms]:
        if term in t:
            score += 3
            hits.append(term)
        elif term in s:
            score += 1
            hits.append(term)
    for term in WEAK_TERMS:
        if term in t:
            score += 2
            hits.append(term)
    if score and any(a in t or a in s for a in ACTION_TERMS):
        score += 1
    return score, hits


def _norm_title(title):
    return re.sub(r'[^\w]+', ' ', title.lower()).strip()[:200]


class FeedError(Exception):
    """A feed address that did not give a feed (shown as the feed's error on Scheme Watch)."""


def _fetch_feed(url):
    """The feed's items. Some sites (PIB) answer their feed address with a web page now and then, with status 200:
    that is tried once more a few seconds later before it counts as a failure."""
    import xml.etree.ElementTree as ET
    for attempt in range(2):
        resp = requests.get(url, headers={'User-Agent': USER_AGENT,
                                          'Accept': 'application/rss+xml, application/xml, text/xml'}, timeout=30)
        resp.raise_for_status()
        try:
            return parse_feed(resp.content)
        except ET.ParseError as exc:
            if attempt == 0:
                time.sleep(5)
                continue
            looks_html = resp.content.lstrip()[:200].lower().startswith((b'<!doctype html', b'<html'))
            raise FeedError('the site sent a web page instead of the feed (it does this while busy); '
                            'it is read again at the next run' if looks_html
                            else f'the feed is not valid XML ({exc}); it is read again at the next run') from exc


def sync_rss_feed(feed):
    from datetime import timedelta
    from .models import SchemeLead

    if not _allowed_by_robots(feed.url):
        return {'checked': 0, 'leads': 0, 'note': 'robots.txt does not allow this feed - skipped'}
    items = _fetch_feed(feed.url)
    recent_titles = set(_norm_title(t) for t in SchemeLead.objects.filter(
        created_at__gte=timezone.now() - timedelta(days=14)).values_list('title', flat=True))
    created = []
    for item in items:
        score, hits = score_item(item['title'], item['summary'], feed.keywords or ())
        if score < MIN_LEAD_SCORE:
            continue
        norm = _norm_title(item['title'])
        if norm in recent_titles or SchemeLead.objects.filter(link=item['link'][:800]).exists():
            continue  # the same story from another outlet, or already seen
        lead = SchemeLead.objects.create(
            feed=feed, title=item['title'][:500], summary=item['summary'][:3000], link=item['link'][:800],
            published_at=item['published'] or timezone.now(), matched_keywords=hits[:10], score=min(score, 50))
        recent_titles.add(norm)
        created.append(str(lead.pk))
    return {'checked': len(items), 'leads': len(created), 'lead_ids': created}


SOURCES = {'hf_dataset': sync_hf_dataset, 'json': sync_json_feed, 'rss': sync_rss_feed}


def sync_all_feeds():
    from .models import SchemeFeed

    total = {'feeds': 0, 'created': 0, 'updated': 0, 'leads': 0, 'failed_feeds': 0, 'per_feed': {}}
    for feed in SchemeFeed.objects.filter(enabled=True):
        total['feeds'] += 1
        try:
            stats = SOURCES[feed.kind](feed)
            stats.pop('created_ids', None)
            stats.pop('lead_ids', None)
            if feed.kind == 'rss':
                feed.last_status = f"ok - {stats.get('checked', 0)} items read, {stats.get('leads', 0)} possible new schemes"
            else:
                feed.last_status = f"ok - {stats.get('created', 0)} new, {stats.get('updated', 0)} updated"
            if stats.get('note'):
                feed.last_status += f" ({stats['note']})"
            total['created'] += stats.get('created', 0)
            total['updated'] += stats.get('updated', 0)
            total['leads'] += stats.get('leads', 0)
        except Exception as exc:
            stats = {'error': str(exc)[:300]}
            feed.last_status = f"error - {str(exc)[:250]}"
            total['failed_feeds'] += 1
            logger.warning('Feed %s failed: %s', feed.name, exc)
        feed.last_synced_at = timezone.now()
        feed.save(update_fields=['state', 'last_synced_at', 'last_status'])
        total['per_feed'][feed.name] = stats
    return total
