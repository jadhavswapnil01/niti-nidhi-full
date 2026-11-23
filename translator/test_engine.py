"""Checks for the translator's batching (no model or GPU needed):  .venv\\Scripts\\python -m unittest test_engine"""
import unittest

from engine import Budget, make_batches, tokens_of


class BudgetTests(unittest.TestCase):
    def test_a_batch_costs_its_padded_size_times_beams(self):
        budget = Budget(10_000)
        # 3 sentences padded to the longest (20 tokens) + room for the answer, for every beam
        cost = budget.cost([10, 20, 15], beams=4)
        self.assertEqual(cost, 4 * 3 * (20 + Budget.answer_room(20)))

    def test_running_out_of_memory_shrinks_it_and_it_stays_smaller(self):
        budget = Budget(10_000, floor=1_000)
        budget.on_oom()
        self.assertEqual(budget.tokens, 7_500)
        for _ in range(5):
            budget.on_oom()
        self.assertGreaterEqual(budget.tokens, 1_000)

    def test_clean_batches_let_it_grow_back_slowly_up_to_where_it_started(self):
        budget = Budget(10_000)
        budget.on_oom()
        for _ in range(19):
            budget.on_ok()
        self.assertEqual(budget.tokens, 7_500)  # not yet
        budget.on_ok()
        self.assertEqual(budget.tokens, 7_875)
        for _ in range(2000):
            budget.on_ok()
        self.assertEqual(budget.tokens, 10_000)


class BatchTests(unittest.TestCase):
    def test_short_sentences_share_a_batch(self):
        sentences = ['Apply online.', 'Bring your Aadhaar card.', 'Visit the office.']
        batches = make_batches(sentences, beams=4, budget=Budget(100_000), max_size=64)
        self.assertEqual(batches, [sorted(sentences, key=len)])

    def test_batches_stay_within_the_budget_and_the_size_cap(self):
        sentences = [('word ' * n).strip() for n in range(1, 120)]
        budget = Budget(20_000)
        batches = make_batches(sentences, beams=4, budget=budget, max_size=16)
        self.assertEqual(sorted(s for b in batches for s in b), sorted(sentences))
        for b in batches:
            self.assertLessEqual(len(b), 16)
            if len(b) > 1:
                self.assertLessEqual(budget.cost([tokens_of(s) for s in b], 4), budget.tokens)

    def test_fewer_beams_fit_more_in_a_batch(self):
        sentences = [('word ' * 40).strip()] * 1 + [f'{i} ' + 'word ' * 40 for i in range(60)]
        wide = make_batches(sentences, beams=4, budget=Budget(30_000), max_size=64)
        narrow = make_batches(sentences, beams=2, budget=Budget(30_000), max_size=64)
        self.assertLess(len(narrow), len(wide))

    def test_one_sentence_too_big_for_the_budget_still_goes_alone(self):
        long = 'word ' * 300
        batches = make_batches([long, 'short one'], beams=4, budget=Budget(100), max_size=64)
        self.assertEqual(batches, [['short one'], [long]])


if __name__ == '__main__':
    unittest.main()


class StartBudgetTests(unittest.TestCase):
    """The budget is measured again after the search and speech models load, while translation is already running."""

    def fakes(self, free, reserved, allocated):
        from types import SimpleNamespace as NS
        cuda = NS(mem_get_info=lambda: (free, 6 * 1024 ** 3), memory_reserved=lambda: reserved,
                  memory_allocated=lambda: allocated)
        param = NS(device=NS(type='cuda'))
        model = NS(parameters=lambda: iter([param]), config=NS(decoder_layers=18, decoder_embed_dim=512))
        return NS(cuda=cuda), model

    def test_memory_torch_holds_for_reuse_counts_as_free(self):
        from engine import start_budget
        mb = 1024 ** 2
        # 200 MB free on the card, but 1.5 GB more sits in PyTorch's cache from the batches that already ran
        torch, model = self.fakes(free=200 * mb, reserved=2000 * mb, allocated=500 * mb)
        self.assertGreater(start_budget(torch, model).tokens, 15_000)

    def test_without_cached_memory_it_is_what_the_card_has_free(self):
        from engine import start_budget
        mb = 1024 ** 2
        torch, model = self.fakes(free=1000 * mb, reserved=0, allocated=0)
        self.assertAlmostEqual(start_budget(torch, model).tokens, int(1000 * mb * 0.7 / (4 * 18 * 512 * 2)), delta=1)
