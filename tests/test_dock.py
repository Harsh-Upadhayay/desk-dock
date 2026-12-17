import os
import tempfile
import time
import unittest
from datetime import date

from dock.collectors import jobhunt, local
from dock.store import Store


class JobHuntRules(unittest.TestCase):
    def test_stages(self):
        cases = {
            "Thank you for applying to HENNGE": "applied",
            "HENNGE's Admission Challenge: You have submitted your coding challenge": "assessment",
            "Interview invitation - Mercari backend": "interview",
            "Update on your application: unfortunately we will not be moving forward": "rejected",
            "We are pleased to offer you the position": "offer",
            "LeetCode Weekly Digest": None,
        }
        for text, want in cases.items():
            self.assertEqual(jobhunt.classify(text), want, text)

    def test_company(self):
        self.assertEqual(jobhunt.company_of("Greenhouse", "no-reply@greenhouse.io",
                                            "Thank you for applying to Mercari"), "Mercari")
        self.assertEqual(jobhunt.company_of("SmartNews Recruiting", "jobs@smartnews.com", "Next steps"), "SmartNews")
        self.assertEqual(jobhunt.company_of("", "careers@paypay.ne.jp", "Hello"), "Paypay")

    def test_noise(self):
        self.assertTrue(jobhunt.NOISE.search("jobalerts-noreply@linkedin.com"))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(os.path.join(tempfile.mkdtemp(), "t.db"))

    def test_furthest_stage_kept_but_rejection_ends(self):
        r = jobhunt.RANK
        self.store.upsert_job("Acme", "applied", "s", 100, r)
        self.store.upsert_job("Acme", "interview", "s", 200, r)
        self.store.upsert_job("Acme", "applied", "s", 300, r)   # a later "application" mail
        self.assertEqual(self.store.jobs()[0]["stage"], "interview")
        self.store.upsert_job("Acme", "rejected", "s", 400, r)
        self.assertEqual(self.store.jobs()[0]["stage"], "rejected")

    def test_sessions(self):
        self.store.start_session("leetcode")
        self.store.start_session("japanese")       # starting one ends the other
        self.assertEqual(self.store.active_session()["track"], "japanese")
        by = self.store.seconds_by_track(time.time() - 60)
        self.assertEqual(set(by), {"leetcode", "japanese"})

    def test_sysdesign_toggle(self):
        first = self.store.sysdesign()[0]["id"]
        self.store.toggle_sysdesign(first)
        self.assertTrue(self.store.sysdesign()[0]["done"])
        self.store.toggle_sysdesign(first)
        self.assertIsNone(self.store.sysdesign()[0]["done"])


class Streak(unittest.TestCase):
    def test_streak_counts_back_from_yesterday(self):
        d = date(2026, 12, 17)
        self.assertEqual(local.streak({date(2026, 12, 16), date(2026, 12, 15)}, d), 2)
        self.assertEqual(local.streak({d, date(2026, 12, 16)}, d), 2)
        self.assertEqual(local.streak(set(), d), 0)


if __name__ == "__main__":
    unittest.main()
