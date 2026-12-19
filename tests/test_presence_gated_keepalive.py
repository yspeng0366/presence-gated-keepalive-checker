import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from presence_gated_keepalive import assess_keepalive, summarize


def record(**over):
    base = {
        "task_id": "example-1",
        "today": "2026-01-02",
        "last_done_date": "2026-01-01",
        "user_present": True,
        "channel_available": True,
        "claimed_by_self": False,
        "claimed_by_peer": False,
        "claim_completed": False,
    }
    base.update(over)
    return base


class TestVerdicts(unittest.TestCase):
    def test_run_now(self):
        out = assess_keepalive(record())
        self.assertEqual(out["verdict"], "run_now")
        self.assertFalse(out["is_failure"])

    def test_offline_skip_not_failure(self):
        out = assess_keepalive(record(user_present=False))
        self.assertEqual(out["verdict"], "skip_user_offline")
        self.assertFalse(out["is_failure"])

    def test_channel_skip(self):
        out = assess_keepalive(record(channel_available=False))
        self.assertEqual(out["verdict"], "skip_channel_unavailable")
        self.assertFalse(out["is_failure"])

    def test_offline_beats_channel(self):
        out = assess_keepalive(record(user_present=False, channel_available=False))
        self.assertEqual(out["verdict"], "skip_user_offline")

    def test_already_done_today(self):
        out = assess_keepalive(record(last_done_date="2026-01-02", user_present=False))
        self.assertEqual(out["verdict"], "already_done_today")

    def test_claim_completed_done(self):
        out = assess_keepalive(record(claimed_by_self=True, claim_completed=True))
        self.assertEqual(out["verdict"], "already_done_today")

    def test_peer_claimed(self):
        out = assess_keepalive(record(claimed_by_peer=True))
        self.assertEqual(out["verdict"], "peer_claimed_skip")
        self.assertFalse(out["is_failure"])

    def test_peer_claimed_even_if_offline(self):
        out = assess_keepalive(record(claimed_by_peer=True, user_present=False))
        self.assertEqual(out["verdict"], "peer_claimed_skip")

    def test_resume_own_claim(self):
        out = assess_keepalive(record(claimed_by_self=True))
        self.assertEqual(out["verdict"], "resume_own_claim")

    def test_own_claim_held_while_offline(self):
        out = assess_keepalive(record(claimed_by_self=True, user_present=False))
        self.assertEqual(out["verdict"], "skip_user_offline")
        self.assertTrue(any("claim is held" in r for r in out["reasons"]))

    def test_missed_no_catchup_noted_but_runs_today(self):
        out = assess_keepalive(record(last_done_date="2025-12-20"))
        self.assertEqual(out["verdict"], "run_now")
        self.assertTrue(any("missed_no_catchup" in r for r in out["reasons"]))

    def test_yesterday_done_no_missed_note(self):
        out = assess_keepalive(record())
        self.assertFalse(any("missed_no_catchup" in r for r in out["reasons"]))

    def test_never_done_runs(self):
        out = assess_keepalive(record(last_done_date=None))
        self.assertEqual(out["verdict"], "run_now")


class TestValidation(unittest.TestCase):
    def verdict(self, r):
        return assess_keepalive(r)["verdict"]

    def test_missing_presence_never_skip(self):
        out = assess_keepalive(record(user_present=None))
        self.assertEqual(out["verdict"], "insufficient_evidence")
        self.assertTrue(out["is_failure"])

    def test_missing_channel_never_skip(self):
        self.assertEqual(self.verdict(record(channel_available=None)), "insufficient_evidence")

    def test_non_bool_presence(self):
        self.assertEqual(self.verdict(record(user_present=1)), "insufficient_evidence")

    def test_non_bool_claim_flag(self):
        self.assertEqual(self.verdict(record(claimed_by_self="yes")), "insufficient_evidence")

    def test_both_claimed_contradiction(self):
        r = record(claimed_by_self=True, claimed_by_peer=True)
        self.assertEqual(self.verdict(r), "insufficient_evidence")

    def test_completed_without_own_claim(self):
        self.assertEqual(self.verdict(record(claim_completed=True)), "insufficient_evidence")

    def test_future_last_done(self):
        self.assertEqual(self.verdict(record(last_done_date="2026-01-03")), "insufficient_evidence")

    def test_impossible_date(self):
        self.assertEqual(self.verdict(record(today="2026-02-30")), "insufficient_evidence")

    def test_datetime_not_date(self):
        self.assertEqual(self.verdict(record(today="2026-01-02T00:00:00Z")), "insufficient_evidence")

    def test_unknown_field_rejected_without_echo(self):
        out = assess_keepalive(record(secret_note="x"))
        self.assertEqual(out["verdict"], "insufficient_evidence")
        self.assertNotIn("secret_note", " ".join(out["reasons"]))

    def test_missing_task_id(self):
        r = record()
        del r["task_id"]
        self.assertEqual(self.verdict(r), "insufficient_evidence")

    def test_non_dict_record(self):
        self.assertEqual(self.verdict("nope"), "insufficient_evidence")

    def test_done_today_needs_no_presence_evidence(self):
        # Completion evidence stands on its own even if presence is unknown.
        out = assess_keepalive(record(last_done_date="2026-01-02", user_present=None))
        self.assertEqual(out["verdict"], "already_done_today")


class TestSummarize(unittest.TestCase):
    def test_counts_and_blocking(self):
        records = [
            record(),
            record(task_id="example-2", user_present=False),
            {"bogus": True},
        ]
        out = summarize(records)
        self.assertEqual(out["total"], 3)
        self.assertEqual(out["counts"]["run_now"], 1)
        self.assertEqual(out["counts"]["skip_user_offline"], 1)
        self.assertEqual(out["counts"]["insufficient_evidence"], 1)
        self.assertEqual(len(out["blocking"]), 2)
        self.assertFalse(out["truncated"])

    def test_generator_input(self):
        self.assertEqual(summarize(record() for _ in range(2))["total"], 2)

    def test_raising_iterable_truncated(self):
        def gen():
            yield record()
            raise RuntimeError("boom")

        out = summarize(gen())
        self.assertEqual(out["total"], 1)
        self.assertTrue(out["truncated"])

    def test_non_iterable(self):
        out = summarize(42)
        self.assertEqual(out["total"], 0)
        self.assertTrue(out["truncated"])


if __name__ == "__main__":
    unittest.main()
