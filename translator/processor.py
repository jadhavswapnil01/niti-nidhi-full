"""Text clean-up before and after IndicTrans2, following AI4Bharat's IndicTransToolkit (IndicProcessor, MIT licence).

The toolkit ships as a Cython extension that needs a C compiler on Windows; this is its English -> Indian-language
path in plain Python. Two differences on purpose:
- figures are not hidden behind <ID1> markers: this model often drops the marker and keeps only its digit ("Rs 32.00
  lakh" came back as "Rs 3 lakh"). Figures go to the model as they are (it copies them well) and engine.py checks
  every number afterwards. Links and e-mail addresses never reach the model (engine.plan cuts them out).
- "6 500" is not turned into "6.500" (that rule is for European digit groups and would change Indian figures).
"""
import regex as re
from indicnlp.tokenize import indic_detokenize
from indicnlp.transliterate.unicode_transliterate import UnicodeIndicTransliterator
from sacremoses import MosesPunctNormalizer, MosesTokenizer

FLORES = {'hindi': 'hin_Deva', 'marathi': 'mar_Deva'}
ISO = {'hin_Deva': 'hi', 'mar_Deva': 'mr'}

# Indian digits in the English text (rare, but scraped pages have them) become ASCII digits, like the toolkit does
_DIGITS = {ord(c): str(i % 10) for i, c in enumerate(
    '०१२३४५६७८९' '০১২৩৪৫৬৭৮৯' '૦૧૨૩૪૫૬૭૮૯' '೦೧೨೩೪೫೬೭೮೯' '୦୧୨୩୪୫୬୭୮୯' '੦੧੨੩੪੫੬੭੮੯')}

_MULTISPACE = re.compile(r'[ ]{2,}')
_DIGIT_SPACE_PERCENT = re.compile(r'(\d) %')
_DOUBLE_QUOT_PUNC = re.compile(r'"([,\.]+)')
_END_BRACKET_SPACE_PUNC = re.compile(r'\) ([\.!:?;,])')
_PUNC = [
    (re.compile(r'\r'), ''),
    (re.compile(r'\(\s*'), '('),
    (re.compile(r'\s*\)'), ')'),
    (re.compile(r'\s:\s?'), ':'),
    (re.compile(r'\s;\s?'), ';'),
    (re.compile(r'[`´‘‚’]'), "'"),
    (re.compile(r'[„“”«»]'), '"'),
    (re.compile(r'[–—]'), '-'),
    (re.compile(r'\.\.\.'), '...'),
    (re.compile(r' %'), '%'),
    (re.compile(r' [?!;]'), lambda m: m.group(0).strip()),
]
_INDIAN_GROUPS = re.compile(r'(\d), (\d{2,3})\b')  # the detokenizer leaves "6, 500"

_en_norm = MosesPunctNormalizer()
_en_tok = MosesTokenizer(lang='en')
_xlit = UnicodeIndicTransliterator()


def _punc_norm(text):
    for pattern, repl in _PUNC:
        text = pattern.sub(repl, text)
    text = _MULTISPACE.sub(' ', text)
    text = _END_BRACKET_SPACE_PUNC.sub(r')\1', text)
    text = _DIGIT_SPACE_PERCENT.sub(r'\1%', text)
    text = _DOUBLE_QUOT_PUNC.sub(r'\1"', text)
    return text.strip()


def prepare(sentence, target):
    """English sentence -> the model's input line ("eng_Latn hin_Deva <tokenized text>")."""
    text = _punc_norm(sentence).translate(_DIGITS)
    text = ' '.join(_en_tok.tokenize(_en_norm.normalize(text.strip()), escape=False)).strip()
    return f'eng_Latn {FLORES[target]} {text}'


def finish(output, target):
    """The model's output -> readable text: native script, spaces around punctuation fixed."""
    iso = ISO[FLORES[target]]
    output = _xlit.transliterate(output, 'hi', iso)
    output = indic_detokenize.trivial_detokenize(output, iso)
    return _INDIAN_GROUPS.sub(r'\1,\2', output)
