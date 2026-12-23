import os
import tempfile
import unittest
from datetime import datetime

import parking

MORNING = datetime(2026, 1, 5, 7, 50)   # invented times, used only by tests
AFTERNOON = datetime(2026, 1, 5, 13, 10)


class ParkingTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.old = parking.DATA_FILE
        parking.DATA_FILE = os.path.join(self.folder.name, "data.csv")
        self.old_settings = parking.SETTINGS_FILE, parking.DEPARTMENTS, parking.ROWS
        parking.SETTINGS_FILE = os.path.join(self.folder.name, "settings.json")

    def tearDown(self):
        parking.DATA_FILE = self.old
        parking.SETTINGS_FILE = self.old_settings[0]
        parking.use_settings(*self.old_settings[1:])
        self.folder.cleanup()

    def test_layout_matches_the_place(self):
        self.assertEqual(len(parking.ROWS), 10)
        self.assertEqual(parking.TOTAL, 440)

    def test_earlier_departments_are_nearer_the_exit(self):
        times = sorted(set(parking.DEPARTMENTS.values()))
        starts = [parking.start_row(t) for t in times]
        self.assertEqual(starts, sorted(set(starts)))
        self.assertEqual(starts[0], 0)

    def test_both_floors_are_equally_near(self):
        names = [name for name, _ in parking.ROWS]
        for ground, first in zip(names[::2], names[1::2]):
            self.assertEqual((ground[:2], first[:3]), ("G-", "F1-"))
            self.assertEqual(ground.split("-")[1], first.split("-")[1])

    def test_leaving_time_beats_department(self):
        self.assertEqual(parking.park("Law", "12:30", now=MORNING)["row"], "G-H1")

    def test_full_row_is_skipped(self):
        self.assertEqual(parking.suggest("13:15", {"G-H1": 60}), "F1-H1")

    def test_goes_back_towards_exit_when_far_end_is_full(self):
        start = parking.start_row("16:00")
        counts = dict(parking.ROWS[start:])
        self.assertEqual(parking.suggest("16:00", counts), parking.ROWS[start - 1][0])

    def test_everything_full(self):
        self.assertIsNone(parking.suggest("13:00", dict(parking.ROWS)))

    def test_park_and_leave(self):
        e = parking.park("BTech", now=MORNING)
        parking.leave(e["id"], "3", "20", now=AFTERNOON)
        saved = parking.load()[0]
        self.assertEqual((saved["actual_out"], saved["bikes_moved"]), ("13:10", "3"))
        self.assertEqual(parking.parked_now(parking.load(), "2026-01-05"), [])
        with self.assertRaises(ValueError):
            parking.leave(e["id"], now=AFTERNOON)

    def test_bad_leave_changes_nothing(self):
        e = parking.park("BTech", now=MORNING)
        with self.assertRaises(ValueError):
            parking.leave(e["id"], "many", now=AFTERNOON)
        self.assertEqual(parking.load()[0]["actual_out"], "")

    def test_cannot_choose_full_row(self):
        for _ in range(20):
            parking.park("BTech", row="G-V1", now=MORNING)
        with self.assertRaises(ValueError):
            parking.park("BTech", row="G-V1", now=MORNING)

    def test_reply_needs_date_and_does_not_use_space(self):
        with self.assertRaises(ValueError):
            parking.add_reply("", "BTech", "far", "07:50", "14:00", now=AFTERNOON)
        parking.add_reply("2026-01-05", "BTech", "far", "07:50", "14:00", now=AFTERNOON)
        self.assertEqual(parking.parked_now(parking.load(), "2026-01-05"), [])

    def test_blank_answers_are_not_counted_as_zero(self):
        parking.add_reply("2026-01-05", "BTech", "far", "07:50", "14:00", now=AFTERNOON)
        r = parking.report(parking.load())
        self.assertEqual(r["moved_known"], 0)
        self.assertIsNone(r["average_wait"])
        self.assertFalse(r["enough"])

    def test_blocked_wait_is_measured(self):
        e = parking.park("BTech", now=MORNING)
        parking.ask_help(e["id"], now=AFTERNOON)
        self.assertTrue(parking.is_blocked(parking.load()[0]))
        parking.help_done(e["id"], now=AFTERNOON.replace(minute=17))
        parking.leave(e["id"], now=AFTERNOON.replace(minute=20))
        self.assertEqual(parking.load()[0]["wait_minutes"], "7")

    def test_leaving_while_blocked_records_wait_and_wipes_code(self):
        e = parking.park("BTech", now=MORNING)
        parking.ask_help(e["id"], now=AFTERNOON)
        parking.leave(e["id"], now=AFTERNOON.replace(minute=30))
        self.assertEqual(parking.load()[0]["wait_minutes"], "20")
        self.assertIsNone(parking.find_by_code(e["code"], now=AFTERNOON))

    def test_cancel_frees_the_space(self):
        e = parking.park("BTech", now=MORNING)
        parking.cancel(e["id"], now=MORNING)
        self.assertEqual(parking.load(), [])

    def test_changing_row_order_changes_the_suggestion(self):
        parking.save_settings("BTech 13:00\nLaw 16:00", "Back 5\nFront 5", now=MORNING)
        self.assertEqual(parking.suggest("13:00", {}), "Back")
        self.assertEqual(parking.suggest("16:00", {}), "Front")

    def test_row_with_bikes_cannot_be_removed(self):
        parking.park("BTech", now=MORNING)
        with self.assertRaises(ValueError):
            parking.save_settings("BTech 13:00", "Other 5", now=MORNING)

    def test_bad_rows_are_skipped_explained_and_kept(self):
        good = parking.park("BTech", now=datetime(2026, 1, 5, 8, 0))
        bad_rows = ["2,2026-01-05,BTech,,far,99:99,13:00,,,,,rider,",
                    "3,yesterday,BTech,,far,08:00,13:00,,,,,rider,",
                    "4,2026-01-05,Magic,,far,08:00,13:00,,,,,rider,",
                    "5,2026-01-05,BTech,,far,08:00,13:00,,07:00,,,rider,",
                    "6,2026-01-05,BTech,,far,08:00,13:00,,,-3,,rider,",
                    "1,2026-01-05,BTech,,far,08:00,13:00,,,,,rider,",
                    "hello"]
        with open(parking.DATA_FILE, "a", encoding="utf-8") as f:
            f.write("\n".join(bad_rows) + "\n")
        entries, bad = parking.read_file()
        self.assertEqual([e["id"] for e in entries], [good["id"]])
        self.assertEqual([line for line, _, _ in bad], [3, 4, 5, 6, 7, 8, 9])
        parking.leave(good["id"], now=AFTERNOON)
        self.assertEqual(len(parking.read_file()[1]), len(bad_rows))

    def test_real_leaving_times_replace_the_timetable(self):
        def add(time):
            parking.add_reply("2026-01-05", "BTech", "far", "07:50", "13:00", time, now=AFTERNOON)
        add("16:30")
        add("16:40")
        self.assertEqual(parking.leaving_times(parking.load())["BTech"], "13:15")
        add("16:50")
        usual = parking.leaving_times(parking.load())
        self.assertEqual(usual["BTech"], "16:40")
        self.assertEqual(parking.suggest("16:40", {}, usual), "G-H3")


if __name__ == "__main__":
    unittest.main()
