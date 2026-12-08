import time
import unittest

from cloudtray import health


class HealthTests(unittest.TestCase):
    def test_stalled_only_after_the_limit_and_reminds_later(self):
        problem, notify, state = health.evaluate(1000, {}, None, True, False, 600)
        self.assertEqual((problem, notify), (None, False))
        problem, notify, state = health.evaluate(1700, state, None, True, False, 600)
        self.assertEqual((problem, notify), ("stalled", True))
        problem, notify, state = health.evaluate(1760, state, None, True, False, 600)
        self.assertEqual((problem, notify), ("stalled", False))
        self.assertTrue(health.evaluate(1700 + health.REPEAT, state, None, True, False, 600)[1])

    def test_login_error_is_reported_at_once_and_clears_when_it_works(self):
        problem, notify, state = health.evaluate(1000, {}, None, True, True, 600)
        self.assertEqual((problem, notify), ("auth", True))
        self.assertEqual(health.evaluate(1100, state, 1100, False, False, 600)[0], None)

    def test_only_new_login_errors_count(self):
        line = "2026/12/08 08:48:14 CRITICAL: couldn't fetch token: invalid_grant: maybe token expired?"
        at = time.mktime(time.strptime(line[:19], "%Y/%m/%d %H:%M:%S"))
        self.assertTrue(health.auth_error_since([line], at - 60))
        self.assertFalse(health.auth_error_since([line], at + 60))
        self.assertFalse(health.auth_error_since(["2026/12/08 08:48:14 ERROR: dial tcp: no route"], 0))
