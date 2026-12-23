"""When a scheduled avalanche run publishes."""

import datetime
import unittest

from load import worker

due = worker("avalanche/due.py")


def at(text):
    return datetime.datetime.fromisoformat(text).replace(tzinfo=datetime.timezone.utc)


class Due(unittest.TestCase):
    # 777 a run on time publishes, and the next start of the same slot does not
    def test_on_time_once(self):
        self.assertTrue(due.should_run(at("2026-12-23T14:20"), at("2026-12-22T18:30")))
        self.assertFalse(due.should_run(at("2026-12-23T14:46"), at("2026-12-23T14:25")))

    # 777 a run three hours late still publishes
    def test_late(self):
        self.assertTrue(due.should_run(at("2026-12-23T17:30"), at("2026-12-23T13:00")))

    # 777 12-21: the day's only run came at 21:01 and was thrown away
    def test_the_day_nothing_was_published(self):
        self.assertTrue(due.should_run(at("2026-12-21T21:01"), at("2026-12-20T18:30")))

    # 777 japan's 23:15 run started after midnight
    def test_past_midnight(self):
        self.assertEqual(due.due_slot(at("2027-01-11T00:40")), at("2027-01-10T23:15"))
        self.assertTrue(due.should_run(at("2027-01-11T00:40"), at("2027-01-10T22:20")))

    # 777 april's last night still counts in may, may's own nights do not
    def test_japan_by_the_slots_month(self):
        self.assertEqual(due.due_slot(at("2027-05-01T00:30")), at("2027-04-30T23:15"))
        self.assertEqual(due.due_slot(at("2027-05-02T23:30")), at("2027-05-02T20:15"))

    # 777 the hours change with the clocks, both ways
    def test_clock_changes(self):
        self.assertEqual(due.due_slot(at("2027-03-27T15:30")), at("2027-03-27T15:15"))
        self.assertEqual(due.due_slot(at("2027-03-28T15:30")), at("2027-03-28T12:15"))
        self.assertEqual(due.due_slot(at("2027-10-30T15:30")), at("2027-10-30T12:15"))
        self.assertEqual(due.due_slot(at("2027-10-31T15:30")), at("2027-10-31T15:15"))

    # 777 before the day's first slot the last evening's counts
    def test_morning_looks_back(self):
        self.assertEqual(due.due_slot(at("2027-06-10T08:00")), at("2027-06-09T20:15"))

    # 777 no bulletin yet
    def test_no_commit(self):
        self.assertTrue(due.should_run(at("2026-12-23T14:20"), None))


if __name__ == "__main__":
    unittest.main()
