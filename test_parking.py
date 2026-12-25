import http.client
import re
import tempfile
import threading
import unittest
from datetime import datetime
from urllib.parse import urlencode

import app
import parking

MORNING = datetime(2026, 1, 5, 7, 50)   # invented times, used only by tests
AFTERNOON = datetime(2026, 1, 5, 13, 10)


class Base(unittest.TestCase):
    """Every test uses its own empty folder, never the real data.csv."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.old_folder = parking.FOLDER
        self.old_settings = parking.DEPARTMENTS, parking.SIZES, parking.EXIT_ROW
        parking.use_folder(self.folder.name)

    def tearDown(self):
        parking.use_folder(self.old_folder)
        parking.use_settings(*self.old_settings)
        self.folder.cleanup()


class ParkingTests(Base):
    def test_layout_matches_the_place(self):
        self.assertEqual(len(parking.SPOTS), 440)
        self.assertEqual(len(set(parking.SPOTS)), 440)
        self.assertEqual(sum(1 for s in parking.SPOTS if s.startswith("G-")), 220)

    def test_nearest_and_farthest_spots(self):
        self.assertEqual(set(parking.SPOTS[:4]), {"G-D10", "G-D11", "F-D10", "F-D11"})
        self.assertEqual({s[2] for s in parking.SPOTS[-20:]}, {"E", "A", "C"})

    def test_earlier_departments_are_nearer_the_exit(self):
        starts = [start for _, start in parking.zones()]
        self.assertEqual(starts, [0, 88, 176, 264, 352])

    def test_both_floors_are_equally_near(self):
        first_zone = parking.SPOTS[:88]
        self.assertEqual(sum(1 for s in first_zone if s.startswith("G-")), 44)

    def test_changing_the_exit_row_moves_the_early_zone(self):
        parking.use_settings(parking.DEPARTMENTS, parking.SIZES, "A")
        self.assertIn(parking.SPOTS[0], ("G-D01", "F-D01"))
        self.assertIn("G-A15", parking.SPOTS[:88])  # only 5 of row A when the exit is at B
        self.assertNotIn("G-C05", parking.SPOTS[:88])

    def test_leaving_time_beats_department(self):
        self.assertEqual(parking.park("Law", "12:30", now=MORNING)["spot"], parking.SPOTS[0])

    def test_sign_areas_cover_every_spot_once(self):
        covered = [f"{floor}-{row}{n:02d}" for _, floors in parking.areas() for floor, rows in floors.items()
                   for row, runs in rows.items() for a, b in runs for n in range(a, b + 1)]
        self.assertEqual(sorted(covered), sorted(parking.SPOTS))

    def test_sign_area_in_words(self):
        first = parking.areas()[0][1]["G"]
        self.assertEqual(parking.area_words("G", first), "row A 1-5, row B 1-14, row C 1-5, all of row D")

    def test_taken_spot_is_skipped(self):
        first = parking.suggest("13:15", {})
        self.assertEqual(parking.suggest("13:15", {first}), parking.SPOTS[1])

    def test_goes_back_towards_exit_when_far_end_is_full(self):
        start = parking.zones()[-1][1]
        self.assertEqual(parking.suggest("16:00", set(parking.SPOTS[start:])), parking.SPOTS[start - 1])

    def test_everything_full(self):
        self.assertIsNone(parking.suggest("13:00", set(parking.SPOTS)))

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

    def test_choosing_a_spot_by_hand(self):
        e = parking.park("BTech", spot="F-C12", now=MORNING)
        self.assertEqual((e["spot"], e["suggested_spot"]), ("F-C12", parking.SPOTS[0]))
        for spot in ("F-C12", "F-C61", "Z-A01"):
            with self.assertRaises(ValueError):
                parking.park("BTech", spot=spot, now=MORNING)

    def test_finding_a_bike_by_spot(self):
        e = parking.park("BTech", spot="F-B09", now=MORNING)
        for typed in ("F-B09", "f b9", "FB09", " f-b9 "):
            self.assertEqual(parking.ticket_at(typed, now=MORNING), e["id"])
        for typed in ("G-B09", "", "9", "F-B099"):
            with self.assertRaises(ValueError):
                parking.ticket_at(typed, now=MORNING)

    def test_undo_leaving(self):
        e = parking.park("BTech", spot="F-B09", now=MORNING)
        parking.leave(e["id"], "2", "5", now=AFTERNOON)
        parking.undo_leave(e["id"], now=AFTERNOON)
        back = parking.load()[0]
        self.assertEqual((back["actual_out"], back["bikes_moved"], back["wait_minutes"]), ("", "", ""))
        parking.leave(e["id"], now=AFTERNOON)
        parking.park("Law", spot="F-B09", now=AFTERNOON)
        with self.assertRaises(ValueError):
            parking.undo_leave(e["id"], now=AFTERNOON)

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

    def add_trips(self, *trips):
        for place, left, moved in trips:
            parking.add_reply("2026-01-05", "BTech", place, "07:50", "13:00", left, moved, now=AFTERNOON)
        return parking.report(parking.load())

    def test_report_compares_early_with_late(self):
        r = self.add_trips(("near", "13:05", "6"), ("far", "14:59", "4"), ("far", "15:00", "1"), ("far", "13:05", ""))
        self.assertEqual(r["groups"][:2], [("Left before 15:00", 2, 5.0), ("Left at 15:00 or later", 1, 1.0)])
        self.addCleanup(setattr, parking, "EARLY", parking.EARLY)
        parking.EARLY = "14:00"
        self.assertEqual(parking.moved_by_group(parking.load())[0], ("Left before 14:00", 1, 6.0))

    def test_report_says_when_the_main_rule_is_in_doubt(self):
        near, far = [("near", "13:05", "3")] * 3, [("far", "13:05", "2")] * 3
        self.assertFalse(self.add_trips(*near, *far[:2])["rule_in_doubt"])   # too few to say
        self.assertTrue(self.add_trips(far[0])["rule_in_doubt"])
        self.assertFalse(self.add_trips(*[("far", "13:05", "9")] * 3)["rule_in_doubt"])

    def test_cancel_frees_the_space(self):
        e = parking.park("BTech", now=MORNING)
        parking.cancel(e["id"], now=MORNING)
        self.assertEqual(parking.load(), [])

    def test_settings_are_saved_and_checked(self):
        sizes = {**parking.SIZES, "F-E": "0"}
        parking.save_settings([("BTech", "13:00"), ("Law", "16:00"), ("", "")], sizes, "C", now=MORNING)
        parking.load_settings()
        self.assertEqual((len(parking.SPOTS), parking.EXIT_ROW, len(parking.DEPARTMENTS)), (420, "C", 2))
        for departments, new, exit_row in (([], sizes, "C"), ([("BTech", "1pm")], sizes, "C"),
                                           ([("BTech", "13:00")], {**sizes, "G-A": "many"}, "C"),
                                           ([("BTech", "13:00")], sizes, "D")):
            with self.assertRaises(ValueError):
                parking.save_settings(departments, new, exit_row, now=MORNING)

    def test_renaming_a_department_keeps_its_history(self):
        parking.park("Law", spot="F-B09", now=MORNING)
        parking.add_reply("2026-01-04", "Law", "far", "07:50", "14:00", "14:10", now=MORNING)
        parking.add_reply("2026-01-04", "BTech", "far", "07:50", "14:00", "14:10", now=MORNING)
        new = [("BTech", "13:15"), ("LLB", "16:00")]
        parking.save_settings(new, parking.SIZES, "B", {"Law": "LLB"}, now=MORNING)
        entries, bad = parking.read_file()
        self.assertEqual(([e["department"] for e in entries], bad), (["LLB", "LLB", "BTech"], []))

    def test_swapping_two_names(self):
        parking.add_reply("2026-01-04", "Law", "far", "07:50", "14:00", now=MORNING)
        parking.add_reply("2026-01-04", "BTech", "far", "07:50", "14:00", now=MORNING)
        parking.save_settings([("Law", "13:15"), ("BTech", "16:00")], parking.SIZES, "B", {"BTech": "Law", "Law": "BTech"}, now=MORNING)
        self.assertEqual([e["department"] for e in parking.load()], ["BTech", "Law"])

    def test_removing_a_department_keeps_its_history(self):
        parking.add_reply("2026-01-04", "Law", "far", "07:50", "14:00", now=MORNING)
        parking.save_settings([("BTech", "13:15")], parking.SIZES, "B", now=MORNING)
        parking.load_settings()  # like starting the app again
        self.assertEqual((len(parking.load()), parking.read_file()[1]), (1, []))
        with self.assertRaises(ValueError):
            parking.park("Law", now=MORNING)

    def test_damaged_settings_do_not_stop_the_tool(self):
        for text in ("", "{half", "[]", '{"departments": {"BTech": "1pm"}, "sizes": {}, "exit_row": "B"}', '{"departments": 5}'):
            with open(parking.SETTINGS_FILE, "w", encoding="utf-8") as f:
                f.write(text)
            parking.load_settings()
            self.assertIn("damaged", parking.SETTINGS_PROBLEM)
            self.assertEqual((len(parking.DEPARTMENTS), len(parking.SPOTS)), (6, 440))
        parking.save_settings(parking.DEPARTMENTS.items(), parking.SIZES, "B", now=MORNING)
        parking.load_settings()
        self.assertEqual(parking.SETTINGS_PROBLEM, "")

    def test_end_of_day_and_undo(self):
        parking.clock = lambda: AFTERNOON
        self.addCleanup(setattr, parking, "clock", datetime.now)
        parking.park("BTech", spot="F-B09", now=datetime(2026, 1, 4, 8, 0))   # forgotten yesterday
        gone = parking.park("BTech", spot="F-B09", now=MORNING)
        parking.leave(gone["id"], "2", now=AFTERNOON)
        parking.park("Law", spot="F-C01", now=MORNING)
        parking.add_reply("2026-01-04", "Law", "far", "07:50", "14:00")       # a rider who did not say when
        self.assertEqual(parking.end_day(), 2)
        self.assertEqual([e["actual_out"] for e in parking.load()], ["unknown", "13:10", "unknown", ""])
        self.assertEqual(parking.parked_now(parking.load(), "2026-01-05"), [])
        self.assertEqual(parking.leaving_times(parking.load())["BTech"], "13:15")  # unknown is never used as a time
        self.assertEqual(parking.report(parking.load())["moved_known"], 1)
        self.assertEqual(parking.undo_end_day(), 1)
        self.assertEqual([e["spot"] for e in parking.parked_now(parking.load(), "2026-01-05")], ["F-C01"])

    def test_spot_with_a_bike_cannot_be_removed(self):
        parking.park("BTech", spot="G-A60", now=MORNING)
        with self.assertRaises(ValueError):
            parking.save_settings([("BTech", "13:00")], {**parking.SIZES, "G-A": "59"}, "B", now=MORNING)

    def test_bad_rows_are_skipped_explained_and_kept(self):
        good = parking.park("BTech", now=datetime(2026, 1, 5, 8, 0))
        bad_rows = ["2,2026-01-05,BTech,,far,99:99,13:00,,,,rider",
                    "3,yesterday,BTech,,far,08:00,13:00,,,,rider",
                    "4,2026-01-05,Magic,,far,08:00,13:00,,,,rider",
                    "5,2026-01-05,BTech,,far,08:00,13:00,07:00,,,rider",
                    "6,2026-01-05,BTech,,far,08:00,13:00,,-3,,rider",
                    "1,2026-01-05,BTech,,far,08:00,13:00,,,,rider",
                    "8,2026-01-05,BTech,,H1,08:00,13:00,,,,gate",
                    "hello"]
        with open(parking.DATA_FILE, "a", encoding="utf-8") as f:
            f.write("\n".join(bad_rows) + "\n")
        entries, bad = parking.read_file()
        self.assertEqual([e["id"] for e in entries], [good["id"]])
        self.assertEqual([line for line, _, _ in bad], [3, 4, 5, 6, 7, 8, 9, 10])
        for (_, reason, _), word in zip(bad, ("time_in", "date", "department", "actual_out", "Bikes|bikes", "twice", "spot", "values")):
            self.assertRegex(reason, word)
        parking.leave(good["id"], now=AFTERNOON)
        self.assertEqual(len(parking.read_file()[1]), len(bad_rows))

    def test_files_with_the_old_columns_still_work(self):
        with open(parking.DATA_FILE, "w", encoding="utf-8") as f:
            f.write("id,date,department,suggested_spot,spot,time_in,planned_out,blocked_at,actual_out,"
                    "bikes_moved,wait_minutes,source,code\n1,2026-01-05,Law,,near,07:50,16:30,,16:35,3,9,rider,\n")
        entries, bad = parking.read_file()
        self.assertEqual((bad, entries[0]["actual_out"], entries[0]["bikes_moved"]), ([], "16:35", "3"))

    def test_real_leaving_times_replace_the_timetable(self):
        def add(time):
            parking.add_reply("2026-01-05", "BTech", "far", "07:50", "13:00", time, now=AFTERNOON)
        add("16:30")
        add("16:40")
        self.assertEqual(parking.leaving_times(parking.load())["BTech"], "13:15")
        add("16:50")
        usual = parking.leaving_times(parking.load())
        self.assertEqual(usual["BTech"], "16:40")
        self.assertEqual(parking.zone_number("16:40", usual), 4)

    def test_early_leavers_today_do_not_move_the_zones(self):
        parking.clock = lambda: AFTERNOON
        self.addCleanup(setattr, parking, "clock", datetime.now)
        for _ in range(3):
            parking.leave(parking.park("BTech", now=MORNING)["id"], now=MORNING.replace(hour=9))
        self.assertEqual(parking.leaving_times(parking.load())["BTech"], "13:15")


class WebsiteTests(Base):

    def setUp(self):
        super().setUp()
        parking.clock = lambda: MORNING
        self.addCleanup(setattr, parking, "clock", datetime.now)
        self.server = app.Server(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, form=None, cookie=""):
        link = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        link.request(method, path, urlencode(form) if form else None, {"Cookie": cookie})
        answer = link.getresponse()
        body = answer.read().decode()
        link.close()
        return answer.status, answer.getheader("Location"), (answer.getheader("Set-Cookie") or "").split(";")[0], body

    def sign_in(self):
        return self.ask("POST", "/login", {"pin": app.get_pin()})[2]

    def test_guard_pages_need_the_pin(self):
        for path in ("/", "/sign", "/history", "/reply", "/settings", "/data.csv"):
            self.assertEqual(self.ask("GET", path)[1], "/login")
        self.assertIn("/login", self.ask("POST", "/park", {"department": "BTech"})[1])
        self.assertEqual(parking.load(), [])
        self.assertEqual(self.ask("GET", "/pin.txt")[0], 404)

    def test_guard_parks_a_bike_and_it_leaves(self):
        guard = self.sign_in()
        there = self.ask("POST", "/park", {"department": "Law", "planned_out": "13:15"}, guard)[1]
        self.assertEqual(there, "/?in=1")
        spot = parking.load()[0]["spot"]
        shown = self.ask("GET", there, cookie=guard)[3]
        self.assertIn(f'<div class="plate">{spot}</div>', shown)
        self.assertIn(f'full here" data-spot="{spot}"', shown)
        self.assertEqual(self.ask("POST", "/out", {"spot": spot.lower(), "bikes_moved": "2"}, guard)[1], "/?out=1")
        self.assertEqual(parking.load()[0]["bikes_moved"], "2")
        self.ask("POST", "/undo", {"kind": "out", "ticket": "1"}, guard)
        self.assertEqual(parking.load()[0]["actual_out"], "")
        self.ask("POST", "/undo", {"kind": "in", "ticket": "1"}, guard)
        self.assertEqual(parking.load(), [])

    def test_a_double_tap_saves_one_bike(self):
        guard = self.sign_in()
        number = re.search(r'name="once" value="(\w+)"', self.ask("GET", "/", cookie=guard)[3])[1]
        first, second = [self.ask("POST", "/park", {"department": "BTech", "once": number}, guard)[1] for _ in range(2)]
        self.assertEqual((first, second, len(parking.load())), ("/?in=1", "/?in=1", 1))
        self.ask("POST", "/out", {"spot": "F-Z99", "once": "x"}, guard)      # a mistake can be sent again
        spot = parking.load()[0]["spot"]
        self.assertEqual(self.ask("POST", "/out", {"spot": spot, "once": "x"}, guard)[1], "/?out=1")

    def test_settings_page_renames(self):
        guard = self.sign_in()
        parking.add_reply("2026-01-04", "Law", "far", "07:50", "14:00", now=MORNING)
        names = [n if n != "Law" else "LLB" for n in parking.DEPARTMENTS]
        form = [("was", n) for n in parking.DEPARTMENTS] + [("name", n) for n in names]
        form += [("time", t) for t in parking.DEPARTMENTS.values()] + list(parking.SIZES.items()) + [("exit_row", "B")]
        self.assertIn("saved", self.ask("POST", "/settings", form, guard)[1])
        self.assertEqual(parking.load()[0]["department"], "LLB")

    def test_end_of_day_button(self):
        guard = self.sign_in()
        self.ask("POST", "/park", {"department": "BTech"}, guard)
        self.assertIn("Mark all 1 as gone", self.ask("GET", "/", cookie=guard)[3])
        self.ask("POST", "/end-day", {"x": "1"}, guard)
        self.assertIn("Undo end of day (1 bikes)", self.ask("GET", "/", cookie=guard)[3])
        self.ask("POST", "/undo-end-day", {"x": "1"}, guard)
        self.assertEqual(parking.load()[0]["actual_out"], "")

    def test_other_time_wins(self):
        self.ask("POST", "/park", {"department": "BTech", "planned_out": "13:15", "other_time": "11:00"}, self.sign_in())
        self.assertEqual(parking.load()[0]["planned_out"], "11:00")

    def test_only_the_guard_can_use_the_site(self):
        for path in ("/student", "/ticket", "/anything"):
            self.assertEqual(self.ask("GET", path)[0], 404)
        for path in ("/checkin", "/help", "/checkout", "/helped"):
            self.assertEqual(self.ask("POST", path, {"department": "BTech", "ticket": "1"})[0], 404)
        self.assertEqual(parking.load(), [])

    def test_every_guard_page_opens(self):
        guard = self.sign_in()
        parking.add_reply("2026-01-04", "Law", "far", "07:50", "14:00", "14:10", now=MORNING)
        for path in ("/", "/sign", "/history", "/reply", "/settings", "/data.csv"):
            self.assertEqual(self.ask("GET", path, cookie=guard)[0], 200)


if __name__ == "__main__":
    unittest.main()
