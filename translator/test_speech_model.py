"""Checks for how sure the speech model is (no model needed):  .venv\\Scripts\\python -m unittest test_speech_model"""
import unittest
from types import SimpleNamespace as Seg

from speech_model import result_of


class ResultTests(unittest.TestCase):
    def test_clear_speech_is_sure(self):
        r = result_of([Seg(text=' आमच्या गावात पाणी नाही', avg_logprob=-0.15, no_speech_prob=0.01)], 'mr')
        self.assertEqual(r['text'], 'आमच्या गावात पाणी नाही')
        self.assertTrue(r['speech'])
        self.assertGreater(r['confidence'], 0.8)

    def test_hindi_or_marathi_heard_as_other_letters_is_unsure(self):
        # Whisper sometimes writes noise or a word it missed in Latin letters; that is not what was said
        r = result_of([Seg(text=' virat kóli keli ég behaðrinn mágda', avg_logprob=-0.3, no_speech_prob=0.02)], 'hi')
        self.assertLess(r['confidence'], 0.5)

    def test_english_words_inside_hindi_are_fine(self):
        r = result_of([Seg(text=' box office का नया हीरो बना', avg_logprob=-0.1, no_speech_prob=0.01)], 'hi')
        self.assertGreater(r['confidence'], 0.8)

    def test_silence_and_subtitle_noise_are_no_speech(self):
        self.assertFalse(result_of([], 'en')['speech'])
        r = result_of([Seg(text=' Thank you for watching.', avg_logprob=-0.4, no_speech_prob=0.2)], 'en')
        self.assertEqual((r['text'], r['speech'], r['confidence']), ('', False, 0.0))
        r = result_of([Seg(text=' hmm', avg_logprob=-1.4, no_speech_prob=0.9)], 'en')  # Whisper's own "no speech" sign
        self.assertFalse(r['speech'])


if __name__ == '__main__':
    unittest.main()
