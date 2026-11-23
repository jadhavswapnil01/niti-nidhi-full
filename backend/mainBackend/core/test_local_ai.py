"""Search with the GPU service's models (bge-m3 vectors and the re-ranker), checked against a fake service; and that
search keeps working when the service is off."""
import hashlib
import re
from unittest import mock

import numpy as np
import requests
from django.test import TestCase, override_settings

from . import assistant, local_ai, search_index
from .models import Scheme, SchemeEmbedding

URL = 'http://ai.test'


def _vec(text, dim=64):
    v = np.zeros(dim)
    for w in re.findall(r'\w+', text.lower()):
        v[int(hashlib.md5(w.encode()).hexdigest()[:6], 16) % dim] += 1
    n = np.linalg.norm(v)
    return (v / n if n else v).tolist()


class FakeAI:
    """/embed: hashed word vectors. /rerank: share of the query's words found in the passage (crop words count double)."""

    def __init__(self, down=False):
        self.down = down
        self.calls = []

    def post(self, url, json=None, **kw):
        if self.down:
            raise requests.ConnectionError('refused')
        self.calls.append(url.rsplit('/', 1)[-1])
        reply = mock.Mock(status_code=200)
        if url.endswith('/embed'):
            reply.json.return_value = {'vectors': [_vec(t) for t in json['texts']]}
        else:
            words = set(re.findall(r'\w+', json['query'].lower()))
            reply.json.return_value = {'scores': [
                sum(2 if w == 'crop' else 1 for w in words if w in p.lower()) / (len(words) + 1) for p in json['passages']]}
        return reply

    def get(self, url, **kw):
        if self.down:
            raise requests.ConnectionError('refused')
        reply = mock.Mock(status_code=200)
        reply.json.return_value = {'ready': True, 'search': {'ready': True}}
        return reply


@override_settings(TRANSLATOR_URL=URL)
class LocalAITests(TestCase):
    def setUp(self):
        local_ai.reset()
        search_index.reset()
        assistant._index.clear()
        self.fake = FakeAI()
        for p in (mock.patch('core.local_ai.requests.post', side_effect=self.fake.post),
                  mock.patch('core.local_ai.requests.get', side_effect=self.fake.get)):
            p.start()
            self.addCleanup(p.stop)
        mk = lambda name, desc: Scheme.objects.create(name=name, description=desc, eligibility='Farmers', benefits='Help',
                                                      department='Agriculture', criteria={})
        self.coconut = mk('Coconut Palm Insurance Scheme', 'Insurance for coconut palm trees against storms')
        self.fasal = mk('Pradhan Mantri Fasal Bima Yojana', 'Crop insurance for farmers against crop loss from weather')
        self.kisan = mk('Pradhan Mantri Kisan Samman Nidhi', 'Rs 6000 a year income support for farmer families')

    def test_vectors_are_made_once_and_again_after_an_edit(self):
        self.assertEqual(local_ai.index_schemes(), 3)
        self.assertEqual(SchemeEmbedding.objects.count(), 3)
        self.assertEqual(local_ai.index_schemes(), 0)
        self.kisan.description = 'Rs 6000 every year in three parts for farmer families'
        self.kisan.save()
        self.assertEqual(local_ai.index_schemes(), 1)

    def test_the_reranker_decides_the_order(self):
        local_ai.index_schemes()
        found = search_index.search('crop insurance', state='Maharashtra', k=3)
        self.assertEqual(found[0][1], self.fasal)
        self.assertIn('rerank', self.fake.calls)
        scores = [s for s, _ in found]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_search_still_works_with_the_service_off(self):
        self.fake.down = True
        local_ai.reset()
        found = search_index.search('crop insurance for farmers', state='Maharashtra', k=3)
        self.assertTrue(found)
        self.assertIn(self.fasal, [s for _, s in found])
        self.assertEqual(local_ai.index_schemes(), 0)  # nothing to do without the service, and no error

    def test_a_down_service_is_not_asked_again_at_once(self):
        self.fake.down = True
        local_ai.reset()
        self.assertFalse(local_ai.available())
        self.fake.down = False
        self.assertFalse(local_ai.available())  # remembered for a while: pages do not wait on it every time
