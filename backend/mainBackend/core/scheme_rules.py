"""Turn free-text scheme eligibility into machine-readable `criteria` and match citizens against it.

The criteria dict (all keys optional - a missing key means "no restriction"):

    {
      "gender":      "female" | "male" | "transgender",
      "min_age":     int,   "max_age": int,
      "max_income":  int,   # annual household income in rupees
      "categories":  ["sc", "st", "obc", "minority", "ews", ...],   # caste/community: user must match ANY
      "occupations": ["farmer", "student", "worker", ...],           # user must match ANY
      "disability":  True,
      "bpl":         True,
      "residence":   "rural" | "urban",
    }

Extraction is deliberately conservative: a rule is only recorded when the text/tags state it
clearly, so the engine under-restricts rather than wrongly rejecting people. Every scheme result
also carries the original text so the citizen can read the official wording.
"""
import re

LAKH = 100_000
CRORE = 10_000_000

# tag (lower-case) -> where it lands in criteria
TAG_CATEGORY = {
    'scheduled caste': 'sc', 'scheduled tribe': 'st', 'other backward class': 'obc',
    'minority': 'minority', 'ews': 'ews', 'vjnt': 'vjnt', 'denotified tribe': 'vjnt',
    'sc': 'sc', 'st': 'st', 'obc': 'obc',
}
TAG_OCCUPATION = {
    'farmer': 'farmer', 'farmers': 'farmer', 'student': 'student', 'students': 'student',
    'worker': 'worker', 'labour': 'worker', 'labourer': 'worker', 'entrepreneur': 'entrepreneur',
    'artisan': 'artisan', 'fisherman': 'fisher', 'fishermen': 'fisher', 'unemployed': 'unemployed',
    'youth': 'youth', 'self employed': 'self_employed', 'self-employed': 'self_employed',
}


def _money(num, unit):
    value = float(num.replace(',', ''))
    unit = (unit or '').lower()
    if unit.startswith('lakh') or unit == 'lac':
        value *= LAKH
    elif unit.startswith('crore'):
        value *= CRORE
    return int(value)


def extract_criteria(tags, eligibility_text, title=''):
    tags_l = [t.strip().lower() for t in (tags or [])]
    text = f" {eligibility_text or ''} ".replace('\n', ' ')
    low = text.lower()
    out = {}

    # gender
    if 'transgender' in low or 'transgender' in tags_l:
        out['gender'] = 'transgender'
    elif 'female' in tags_l or 'women' in tags_l or 'woman' in tags_l or 'girl' in tags_l:
        # tags often over-include; require that the eligibility text does not also name men
        if not re.search(r'\b(men|male|boys?)\b', re.sub(r'wo(men|man)|fe(male)', '', low)):
            out['gender'] = 'female'
    elif re.search(r'\b(women|woman|female|girl|widow|mahila)\b', low) and not re.search(r'\b(men|male|boy)s?\b', low):
        out['gender'] = 'female'

    # age
    m = re.search(r'(\d{1,2})\s*(?:to|-|–|and)\s*(\d{1,2})\s*years', low)
    if m and int(m.group(1)) < int(m.group(2)) <= 100:
        out['min_age'], out['max_age'] = int(m.group(1)), int(m.group(2))
    else:
        m = re.search(r'(?:above|over|at least|minimum(?: age)?(?: of)?|not less than|more than|completed)\s*(\d{1,2})\s*years', low)
        if m:
            out['min_age'] = int(m.group(1))
        m = re.search(r'(?:below|under|up ?to|not (?:more|exceeding)(?: than)?|maximum(?: age)?(?: of)?|less than)\s*(\d{1,2})\s*years', low)
        if m:
            out['max_age'] = int(m.group(1))
        # reversed phrasing: "18 years and above", "60 years of age or older", "35 years or below"
        m = re.search(r'(\d{1,2})\s*years?(?:\s*of age)?\s*(?:and|or|&)\s*(?:above|more|older|over)', low)
        if m and 'min_age' not in out:
            out['min_age'] = int(m.group(1))
        m = re.search(r'(\d{1,2})\s*years?(?:\s*of age)?\s*(?:and|or|&)\s*(?:below|less|younger|under)', low)
        if m and 'max_age' not in out:
            out['max_age'] = int(m.group(1))
    if re.search(r'senior citizens?|elderly|old age', low) and 'min_age' not in out:
        out['min_age'] = 60
    if 'min_age' in out and out['min_age'] < 5:
        out.pop('min_age')

    # income
    m = re.search(
        r'income[^.]{0,80}?(?:below|less than|not (?:more than|exceed(?:ing)?)|up ?to|within|under|does not exceed|should not exceed)[^0-9₹]{0,20}'
        r'(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?)?', low)
    if m:
        amount = _money(m.group(1), m.group(2))
        if 5_000 <= amount <= 50 * LAKH:
            out['max_income'] = amount

    # caste / community
    cats = {TAG_CATEGORY[t] for t in tags_l if t in TAG_CATEGORY}
    for pat, key in ((r'\bscheduled castes?\b|\bsc\b', 'sc'), (r'\bscheduled tribes?\b|\bst\b', 'st'),
                     (r'\bobc\b|other backward', 'obc'), (r'\bminorit', 'minority'), (r'\bews\b|economically weaker', 'ews')):
        if re.search(pat, low):
            cats.add(key)
    if cats:
        out['categories'] = sorted(cats)

    # occupation
    occ = {TAG_OCCUPATION[t] for t in tags_l if t in TAG_OCCUPATION}
    for pat, key in ((r'\bfarmers?\b|cultivat|landholding', 'farmer'), (r'\bstudents?\b', 'student'),
                     (r'\b(?:building|construction|unorganised|unorganized) workers?\b|\blabou?rers?\b', 'worker'),
                     (r'\bfisher', 'fisher'), (r'\bartisans?\b|\bweavers?\b', 'artisan'), (r'\bentrepreneurs?\b', 'entrepreneur')):
        if re.search(pat, low):
            occ.add(key)
    if occ:
        out['occupations'] = sorted(occ)

    # disability / BPL / residence
    if re.search(r'disabilit|differently abled|divyang|handicap', low) or \
       any(t in tags_l for t in ('person with disability', 'differently abled', 'divyang')):
        out['disability'] = True
    if re.search(r'\bbpl\b|below poverty line|antyodaya|\bpoor famil', low) or 'bpl' in tags_l:
        out['bpl'] = True
    if re.search(r'\brural\b|\bvillage\b|gram panchayat', low) and not re.search(r'\burban\b|\bcity\b|municipal', low):
        out['residence'] = 'rural'
    elif re.search(r'\burban\b', low) and not re.search(r'\brural\b', low):
        out['residence'] = 'urban'

    # ---- soft vs hard: weak evidence must never exclude anyone, only say "maybe"
    soft = []
    preference_words = re.search(r'prefer|priority|additional|extra|relaxation|reserv|higher|special incentive|enhanced', low)
    groups = sum(1 for k in ('gender', 'categories', 'disability') if k in out)
    strong_gender = re.search(
        r'(?:only|exclusively|solely)\s+(?:for\s+)?(?:women|female|girls?)|'
        r'(?:women|female|girl)s?\s+(?:applicants?|candidates?|beneficiar\w*|aged|above|belonging|who|from|of age|between)|'
        r'(?:applicant|beneficiary|candidate)\s+(?:must|should)\s+be\s+(?:a\s+)?(?:woman|female)', low)
    if 'gender' in out and not strong_gender:
        soft.append('gender')
    for k in ('categories', 'disability'):
        if k in out and (groups >= 2 or preference_words):
            soft.append(k)
    if soft:
        out['soft'] = soft
    return out


# ---------------------------------------------------------------- matching
def check_scheme(criteria, profile):
    """Compare one citizen profile with one scheme's criteria.

    profile keys (all optional): gender, age, income, category, occupation, disability, bpl, residence, state
    Returns (status, reasons) where status is 'eligible' | 'maybe' | 'not_eligible' and reasons is a
    list of {"rule", "ok": True|False|None, "text"} - None means "we don't know, please confirm".
    """
    reasons = []
    failed = False
    unknown = False

    soft_keys = set((criteria or {}).get('soft', []))
    soft_map = {'gender': 'gender', 'categories': 'category', 'disability': 'disability'}
    soft_rules = {soft_map[k] for k in soft_keys if k in soft_map}

    def rule(name, ok, text):
        nonlocal failed, unknown
        if ok is False and name in soft_rules:
            ok, text = None, text + ' (preferred group - you may still qualify, please confirm)'
        reasons.append({'rule': name, 'ok': ok, 'text': text})
        if ok is False:
            failed = True
        elif ok is None:
            unknown = True

    c = criteria or {}

    if 'gender' in c:
        g = (profile.get('gender') or '').lower()
        rule('gender', None if not g else g == c['gender'], f"For {c['gender']} applicants")
    age = profile.get('age')
    if 'min_age' in c or 'max_age' in c:
        lo, hi = c.get('min_age'), c.get('max_age')
        label = f"Age {lo or 0}{'-' + str(hi) if hi else '+'}"
        if age is None:
            rule('age', None, label)
        else:
            rule('age', (lo is None or age >= lo) and (hi is None or age <= hi), label)
    if 'max_income' in c:
        inc = profile.get('income')
        label = f"Annual income up to ₹{c['max_income']:,}"
        rule('income', None if inc is None else inc <= c['max_income'], label)
    if 'categories' in c:
        cat = (profile.get('category') or '').lower()
        label = 'Category: ' + ' / '.join(x.upper() for x in c['categories'])
        rule('category', None if not cat else cat in c['categories'], label)
    if 'occupations' in c:
        occ = (profile.get('occupation') or '').lower()
        label = 'Occupation: ' + ' / '.join(c['occupations'])
        rule('occupation', None if not occ else occ in c['occupations'], label)
    if c.get('disability'):
        d = profile.get('disability')
        rule('disability', None if d is None else bool(d), 'Person with disability')
    if c.get('bpl'):
        b = profile.get('bpl')
        rule('bpl', None if b is None else bool(b), 'Below poverty line household')
    if 'residence' in c:
        r = (profile.get('residence') or '').lower()
        rule('residence', None if not r else r == c['residence'], f"{c['residence'].title()} area residents")

    if failed:
        return 'not_eligible', reasons
    if unknown:
        return 'maybe', reasons
    return 'eligible', reasons
