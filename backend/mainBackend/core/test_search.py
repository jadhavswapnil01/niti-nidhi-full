"""Scheme search behind Sahayak and the app's search box: keywords in three languages, meaning, names, and the
help-note guards. Runs on fake embeddings and without the GPU service (it falls back by itself)."""
from django.test import TestCase, override_settings

from . import assistant, search_index, translation
from .models import Scheme, Translation


def scheme(name, description, benefits='Financial help', eligibility='All citizens', state=''):
    return Scheme.objects.create(name=name, description=description, eligibility=eligibility, benefits=benefits,
                                 department='Agriculture', criteria={}, state=state)


def translated(text, lang, out):
    Translation.objects.create(source_hash=translation.key(text), lang=lang, text=out)


@override_settings(TRANSLATOR_URL='')
class TokenTests(TestCase):
    def test_marathi_and_hindi_endings_share_a_root(self):
        self.assertTrue(set(search_index.tokens('शेतकऱ्यांसाठी')) & set(search_index.tokens('शेतकरी')))
        self.assertTrue(set(search_index.tokens('पेंशन')) & set(search_index.tokens('पेन्शन')))  # two spellings
        self.assertTrue(set(search_index.tokens('widows')) & set(search_index.tokens('widow')))

    def test_small_words_are_dropped(self):
        self.assertEqual(search_index.tokens('what is the scheme for me'), [])


@override_settings(TRANSLATOR_URL='')
class SearchTests(TestCase):
    def setUp(self):
        search_index.reset()
        assistant._index.clear()
        self.kisan = scheme('Pradhan Mantri Kisan Samman Nidhi', 'Income support of Rs 6000 a year for farmer families')
        self.bima = scheme('Pradhan Mantri Fasal Bima Yojana', 'Crop insurance for farmers against crop loss')
        self.sukanya = scheme('Sukanya Samriddhi Yojana', 'A small savings account opened in the name of a girl child',
                              benefits='High interest on deposits for the girl child')
        self.pond = scheme('Magel Tyala Shettale', 'Subsidy for an individual farm pond for irrigation', state='Maharashtra')
        self.goa = scheme('Goa Fisherman Scheme', 'Boats for fishermen in Goa', state='Goa')
        translated('Sukanya Samriddhi Yojana', 'marathi', 'सुकन्या समृद्धी योजना')
        translated('Magel Tyala Shettale', 'marathi', 'मागेल त्याला शेततळे')
        assistant.index_schemes()

    def names(self, query, k=3):
        return [s.name for _, s in search_index.search(query, state='Maharashtra', k=k)]

    def test_marathi_name_found_through_its_stored_translation(self):
        self.assertEqual(self.names('शेततळे अनुदान')[0], 'Magel Tyala Shettale')
        self.assertEqual(self.names('सुकन्या योजना')[0], 'Sukanya Samriddhi Yojana')

    def test_misspelt_name_still_found(self):
        self.assertEqual(self.names('sukanya samridhi')[0], 'Sukanya Samriddhi Yojana')
        self.assertEqual(self.names('fasal bima')[0], 'Pradhan Mantri Fasal Bima Yojana')

    def test_other_states_never_come_back(self):
        self.assertNotIn('Goa Fisherman Scheme', self.names('boats for fishermen', k=10))

    def test_scores_stay_between_zero_and_one_and_in_order(self):
        found = search_index.search('crop insurance', state='Maharashtra', k=5)
        scores = [s for s, _ in found]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(all(0 <= s <= 1 for s in scores))
        self.assertEqual(found[0][1], self.bima)

    def test_new_scheme_is_found_without_a_restart(self):
        scheme('Pradhan Mantri Ujjwala Yojana', 'Free LPG gas connection for poor women')
        self.assertEqual(self.names('free gas connection')[0], 'Pradhan Mantri Ujjwala Yojana')


@override_settings(TRANSLATOR_URL='')
class QuickReplyAndHelpTests(TestCase):
    def setUp(self):
        search_index.reset()
        assistant._index.clear()
        scheme('Pradhan Mantri Awaas Yojana - Gramin', 'Money to build a pucca house for poor families in villages')

    def test_greetings_and_thanks_need_no_llm(self):
        for q, lang in [('hello', 'english'), ('Namaste!', 'english'), ('नमस्ते', 'hindi'), ('धन्यवाद', 'marathi'),
                        ('thank you so much', 'english')]:
            self.assertTrue(assistant.quick_reply(q, lang), q)
        self.assertIn('नमस्कार', assistant.quick_reply('नमस्ते', 'marathi'))
        for q in ('hello, I need a pension for my mother', 'thank you, now tell me about crop insurance', 'help'):
            self.assertIsNone(assistant.quick_reply(q, 'english'), q)

    def test_money_for_a_house_is_not_a_fraud_warning(self):
        found = assistant.find('मला घर बांधण्यासाठी पैसे पाहिजेत', None, 'marathi')
        self.assertIsNone(found['help'])
        found = assistant.find('someone asked me for OTP to release my scheme money', None, 'english')
        self.assertEqual(found['help']['id'], 'fraud')

    def test_a_scheme_question_is_not_the_jobs_note(self):
        self.assertNotEqual((assistant.find('शेतकऱ्यांसाठी विहीर योजना', None, 'marathi')['help'] or {}).get('id'), 'jobs')
        self.assertEqual(assistant.find('how do I apply for a job vacancy in my village', None, 'english')['help']['id'], 'jobs')


@override_settings(TRANSLATOR_URL='')
class HelpNoteGuardTests(TestCase):
    """A help note is used only when the question names its subject: the emergency numbers are not the answer to
    "pmay", and the certificate how-to is not the answer to "money every year for farmers"."""

    def setUp(self):
        assistant._index.clear()
        self.owners, self.mat = assistant._help_matrix()

    def closest_to(self, note_id, query):
        """best_help for a question whose meaning is exactly that of the note's first example question."""
        qvec = self.mat[self.owners.index(note_id)]
        found, _ = assistant.best_help(qvec, query)
        return (found or {}).get('id')

    def test_every_example_question_passes_its_own_guard(self):
        from .assistant_help import HELP
        for h in HELP:
            for q in h['q']:
                self.assertTrue(any(w in q.lower() for w in h['needs']), f"{h['id']}: {q}")

    def test_scheme_questions_do_not_get_the_emergency_numbers(self):
        for q in ('pmay', 'budhape ki pension', 'विधवा महिलांना मदत'):
            self.assertNotEqual(self.closest_to('emergency', q), 'emergency', q)
        for q in ('ambulance number', 'women helpline', 'पुलिस को कैसे बुलाएं', 'रुग्णवाहिका क्रमांक'):
            self.assertEqual(self.closest_to('emergency', q), 'emergency', q)

    def test_money_questions_do_not_get_the_certificate_how_to(self):
        for q in ('kisan ko har saal paisa', 'शेतकऱ्यांना दरवर्षी पैसे मिळणारी योजना'):
            self.assertNotEqual(self.closest_to('income_caste_certificate', q), 'income_caste_certificate', q)
        for q in ('how to get an income certificate', 'उत्पन्नाचा दाखला कसा काढायचा', 'jati praman patra'):
            self.assertEqual(self.closest_to('income_caste_certificate', q), 'income_caste_certificate', q)

    def test_naming_a_scheme_is_not_asking_which_schemes_fit_me(self):
        self.assertNotEqual(self.closest_to('profile_matching', 'घरकुल योजना'), 'profile_matching')
        for q in ('which schemes am I eligible for', 'मेरे लिए कौन सी योजना है', 'मला कोणत्या योजना मिळतील'):
            self.assertEqual(self.closest_to('profile_matching', q), 'profile_matching', q)


class QueryExpansionTests(TestCase):
    def test_everyday_words_bring_the_english_scheme_words(self):
        for q, words in [('शेततळे अनुदान', ['farm pond', 'subsidy']), ('बुढ़ापे में पेंशन', ['old age', 'pension']),
                         ('kisan ko har saal paisa', ['farmer', 'every year']), ('घरकुल योजना', ['awas']),
                         ('विधवा महिलांना मदत', ['widow pension'])]:
            extra = assistant.expand_query(q)
            for w in words:
                self.assertIn(w, extra, q)


@override_settings(TRANSLATOR_URL='')
class WarmUpTests(TestCase):
    """After a restart the first question should not wait while the indexes are built."""

    def test_warm_up_builds_the_keyword_index_and_help_vectors(self):
        search_index.reset()
        assistant._index.clear()
        scheme('Pradhan Mantri Kisan Samman Nidhi', 'Income support of Rs 6000 a year for farmer families')
        assistant.warm_up()
        self.assertIn('index', search_index._cache)
        self.assertIn('help', assistant._index)

    def test_only_the_serving_process_warms_up(self):
        from .apps import should_warm_up
        self.assertFalse(should_warm_up({}))  # tests, the scheduler, other manage.py commands
        self.assertTrue(should_warm_up({'RUN_MAIN': 'true'}))  # the runserver process that answers requests
        self.assertTrue(should_warm_up({'SEARCH_WARMUP': '1'}))  # any other server
        self.assertFalse(should_warm_up({'RUN_MAIN': 'true', 'SEARCH_WARMUP': '0'}))
