import unittest

from guardrails import replay


class LatencyReplay(unittest.TestCase):
    def test_gap_is_identical_but_the_shelf_experience_is_not(self):
        baseline, faster, slower = replay()
        _, shelf, gap, original, revised = baseline
        self.assertAlmostEqual(shelf.now, 1228.116906, places=5)
        self.assertAlmostEqual(gap.now, 143.361744, places=5)
        self.assertEqual((original, revised), ("Stop and look", "Stop and look"))
        self.assertAlmostEqual(faster[2].now, slower[2].now)
        self.assertAlmostEqual(faster[2].now, gap.now - 60)
        self.assertAlmostEqual(faster[1].now, shelf.now - 60)
        self.assertEqual(slower[1].now, shelf.now)
        for case in (faster, slower):
            self.assertEqual(case[2].before, gap.before)
            self.assertEqual(case[1].before, shelf.before)

    def test_budget_blocks_the_false_recovery(self):
        _, faster, slower = replay()
        self.assertEqual(faster[3:], ("On track", "On track"))
        self.assertEqual(slower[3:], ("On track", "Stop and look"))
