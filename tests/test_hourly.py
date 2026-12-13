"""Evening (hourly) checks and the drift check (DEC-115, DEC-117, DEC-122)."""
import contextlib
import datetime as dt
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import bayan_update as bayan_cli  # noqa: E402
import hijri_drift as drift  # noqa: E402
import hijri_lib as lib  # noqa: E402
import hijri_update as cli  # noqa: E402
from test_hijri import page  # noqa: E402

D = dt.date


def state_with(months, latest):
    """months: [(year, month, 'YYYY-MM-DD', length)], latest: (date, year, month, day)."""
    state = lib.empty_state()
    state["months"] = [{"year": y, "month": m, "start": s, "length": n, "sources": ["dar-alifta"]}
                       for y, m, s, n in months]
    state["latest"] = {"date": latest[0], "year": latest[1], "month": latest[2], "day": latest[3]}
    return state


# Month 1448-7 starts 2026-12-10; counted day 29 is 2027-01-07, day 30 is 2027-01-08.
BASE = state_with([(1448, 6, "2026-11-11", 29), (1448, 7, "2026-12-10", None)], ("2026-12-12", 1448, 7, 3))


class HourlyRuleTests(unittest.TestCase):
    def test_counted_days_29_and_30_check_while_next_month_is_unknown(self):
        for today in (D(2027, 1, 7), D(2027, 1, 8)):
            with self.subTest(today):
                self.assertTrue(lib.should_fetch_hourly(BASE, today)[0])

    def test_other_days_do_not_check_hourly(self):
        for today in (D(2026, 12, 13), D(2027, 1, 1), D(2027, 1, 6), D(2027, 1, 11), D(2027, 1, 12)):
            with self.subTest(today):
                self.assertFalse(lib.should_fetch_hourly(BASE, today)[0])

    def test_unrecorded_new_month_is_still_checked_on_its_days_1_and_2(self):
        for today in (D(2027, 1, 9), D(2027, 1, 10)):  # counted 31 and 32 = real days 1 and 2
            with self.subTest(today):
                self.assertTrue(lib.should_fetch_hourly(BASE, today)[0])

    def test_recorded_new_month_is_confirmed_hourly_on_its_days_1_and_2_only(self):
        state = state_with([(1448, 7, "2026-12-10", 29), (1448, 8, "2027-01-08", None)], ("2027-01-08", 1448, 8, 1))
        self.assertTrue(lib.should_fetch_hourly(state, D(2027, 1, 8))[0])
        self.assertTrue(lib.should_fetch_hourly(state, D(2027, 1, 9))[0])
        self.assertFalse(lib.should_fetch_hourly(state, D(2027, 1, 10))[0])

    def test_stops_once_the_next_month_is_recorded(self):
        state = state_with([(1448, 7, "2026-12-10", 29), (1448, 8, "2027-01-08", None)], ("2027-01-07", 1448, 7, 29))
        self.assertFalse(lib.should_fetch_hourly(state, D(2027, 1, 7))[0])  # day 29 of the old month: stop

    def test_new_month_recorded_early_is_still_confirmed_on_its_days_1_and_2(self):
        # A statement recorded the next start but `latest` is still the old month's day 29 (stale).
        state = state_with([(1448, 7, "2026-12-10", 29), (1448, 8, "2027-01-08", None)], ("2027-01-07", 1448, 7, 29))
        for today in (D(2027, 1, 8), D(2027, 1, 9)):  # counted days 30 and 31, real days 1 and 2
            with self.subTest(today):
                self.assertTrue(lib.should_fetch_hourly(state, today)[0])
                self.assertTrue(lib.drift_due(state, today, hourly=True))
        self.assertFalse(lib.should_fetch_hourly(state, D(2027, 1, 10))[0])  # day 3

    def test_same_day_can_be_checked_again(self):
        state = state_with([(1448, 7, "2026-12-10", None)], ("2027-01-07", 1448, 7, 29))
        self.assertTrue(lib.should_fetch_hourly(state, D(2027, 1, 7))[0])  # the daily rule would skip it

    def test_year_rollover_looks_for_month_1_of_next_year(self):
        state = state_with([(1448, 12, "2027-05-01", None)], ("2027-05-29", 1448, 12, 29))
        self.assertTrue(lib.should_fetch_hourly(state, D(2027, 5, 29))[0])
        state["months"].append({"year": 1449, "month": 1, "start": "2027-05-30", "length": None, "sources": ["x"]})
        self.assertFalse(lib.should_fetch_hourly(state, D(2027, 5, 29))[0])

    def test_no_data_checks(self):
        self.assertTrue(lib.should_fetch_hourly(lib.empty_state(), D(2027, 1, 7))[0])

    def test_clock_before_the_last_observation_is_an_error(self):
        with self.assertRaises(lib.DataError):
            lib.should_fetch_hourly(BASE, D(2026, 12, 11))


class DriftRuleTests(unittest.TestCase):
    def test_daily_runs_always_compare(self):
        self.assertTrue(lib.drift_due(BASE, D(2026, 12, 20), hourly=False))

    def test_evening_runs_compare_on_days_29_30_1_2_only(self):
        state = state_with([(1448, 7, "2026-12-10", None)], ("2027-01-03", 1448, 7, 25))
        due = [25 + n for n in range(0, 9)
               if lib.drift_due(state, D(2027, 1, 3) + dt.timedelta(days=n), hourly=True)]
        self.assertEqual(due, [29, 30, 31, 32])  # counted days 31 and 32 are the real days 1 and 2 of the next month

    def test_evening_runs_compare_on_the_recorded_days_1_and_2_too(self):
        state = state_with([(1448, 8, "2027-01-08", None)], ("2027-01-08", 1448, 8, 1))
        due = [1 + n for n in range(0, 5)
               if lib.drift_due(state, D(2027, 1, 8) + dt.timedelta(days=n), hourly=True)]
        self.assertEqual(due, [1, 2])

class DeriveDateTests(unittest.TestCase):
    def test_day_inside_a_known_month(self):
        self.assertEqual(lib.derive_date(BASE, D(2026, 12, 12)), (1448, 7, 3))
        self.assertEqual(lib.derive_date(BASE, D(2026, 12, 10)), (1448, 7, 1))

    def test_last_day_of_a_month_with_known_length(self):
        self.assertEqual(lib.derive_date(BASE, D(2026, 12, 9)), (1448, 6, 29))  # a 29-day month ends on day 29
        self.assertEqual(lib.derive_date(BASE, D(2026, 12, 10)), (1448, 7, 1))

    def test_unknown_length_allows_up_to_day_30_only(self):
        self.assertEqual(lib.derive_date(BASE, D(2027, 1, 8)), (1448, 7, 30))
        self.assertIsNone(lib.derive_date(BASE, D(2027, 1, 9)))

    def test_before_the_first_recorded_month(self):
        self.assertIsNone(lib.derive_date(BASE, D(2026, 11, 10)))

    def test_chooses_the_latest_started_month_by_value_not_by_position(self):
        state = state_with([(1448, 7, "2026-12-10", None), (1448, 6, "2026-11-11", 29)], ("2026-12-12", 1448, 7, 3))
        self.assertEqual(lib.derive_date(state, D(2026, 12, 12)), (1448, 7, 3))


class DriftCliTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "hijri.json")
        lib.save_state(self.path, BASE)

    def tearDown(self):
        self.dir.cleanup()

    def run_cli(self, today, fetch, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = drift.main(["--state", self.path, "--today", today, *extra], fetch=fetch)
        return code, out.getvalue(), err.getvalue()

    def test_same_date_exits_0(self):
        code, out, _ = self.run_cli("2026-12-12", lambda: page(greg="12 ديسمبر 2026", hijri="3 رجب 1448"))
        self.assertEqual(code, 0)
        self.assertIn("same", out)

    def test_different_day_is_drift_exit_3(self):
        code, out, _ = self.run_cli("2026-12-12", lambda: page(greg="12 ديسمبر 2026", hijri="4 رجب 1448"))
        self.assertEqual(code, 3)
        self.assertIn("DRIFT", out)

    def test_month_the_data_does_not_know_yet_is_drift(self):
        code, out, _ = self.run_cli("2027-01-09", lambda: page(greg="9 يناير 2027", hijri="1 شعبان 1448", weekday="السبت"))
        self.assertEqual(code, 3)
        self.assertIn("not covered", out)

    def test_page_that_cannot_be_read_exits_2_not_3(self):
        def broken():
            raise lib.DataError("fetch failed: boom")
        self.assertEqual(self.run_cli("2026-12-12", broken)[0], 2)
        self.assertEqual(self.run_cli("2026-12-12", lambda: "<html>changed</html>")[0], 2)

    def test_stale_page_exits_2(self):
        code, _, err = self.run_cli("2026-12-12", lambda: page(greg="11 ديسمبر 2026", hijri="2 رجب 1448"))
        self.assertEqual(code, 2)
        self.assertIn("stale", err)

    def test_evening_run_mid_month_does_not_visit_the_page(self):
        calls = []
        code, out, _ = self.run_cli("2026-12-12", lambda: calls.append(1), "--hourly")
        self.assertEqual((code, calls), (0, []))
        self.assertIn("skip", out)

    def test_evening_run_on_day_30_visits_the_page(self):
        code, _, _ = self.run_cli("2027-01-08", lambda: page(greg="8 يناير 2027", hijri="30 رجب 1448", weekday="الجمعة"), "--hourly")
        self.assertEqual(code, 0)

    def test_bad_state_file_exits_2(self):
        with open(self.path, "w") as f:
            f.write("{not json")
        self.assertEqual(self.run_cli("2026-12-12", lambda: page())[0], 2)


class HourlyCliTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "hijri.json")
        lib.save_state(self.path, state_with([(1448, 7, "2026-12-10", None)], ("2027-01-07", 1448, 7, 29)))

    def tearDown(self):
        self.dir.cleanup()

    def run_update(self, today, fetch, *extra):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return cli.main(["--state", self.path, "--today", today, *extra], fetch=fetch)

    def test_page_is_visited_every_hour_until_the_new_month_shows(self):
        calls = []
        def old():
            calls.append(1)
            return page(greg="7 يناير 2027", hijri="29 رجب 1448", weekday="الخميس")
        for _ in range(3):
            self.assertEqual(self.run_update("2027-01-07", old, "--hourly"), 0)
        self.assertEqual(len(calls), 3)
        # Without --hourly the same-day rule still skips.
        self.assertEqual(self.run_update("2027-01-07", old), 0)
        self.assertEqual(len(calls), 3)
        # The next day the page shows day 1 of the new month: recorded, and the hourly checks stop.
        new = lambda: page(greg="8 يناير 2027", hijri="1 شعبان 1448", weekday="الجمعة")  # noqa: E731
        self.assertEqual(self.run_update("2027-01-08", new, "--hourly"), 0)
        state = lib.load_state(self.path)
        self.assertEqual([m["start"] for m in state["months"]], ["2026-12-10", "2027-01-08"])
        # Day 1 of the new month keeps being confirmed every hour (the page is read, nothing changes) ...
        again = []
        def confirm():
            again.append(1)
            return page(greg="8 يناير 2027", hijri="1 شعبان 1448", weekday="الجمعة")
        self.assertEqual(self.run_update("2027-01-08", confirm, "--hourly"), 0)
        self.assertEqual(len(again), 1)
        # ... and from the third day on the evening runs do nothing.
        later = []
        self.assertEqual(self.run_update("2027-01-10", lambda: later.append(1), "--hourly"), 0)
        self.assertEqual(later, [])

    def test_failed_hourly_check_writes_nothing_and_exits_2(self):
        with open(self.path, encoding="utf-8") as f:
            before = f.read()
        def broken():
            raise lib.DataError("fetch failed: boom")
        self.assertEqual(self.run_update("2027-01-07", broken, "--hourly"), 2)
        with open(self.path, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)

    def test_statement_check_follows_the_same_rule(self):
        lib.save_state(self.path, BASE)
        for today, visits in (("2027-01-07", True), ("2026-12-20", False)):
            with self.subTest(today):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    code = bayan_cli.main(["--state", self.path, "--today", today, "--hourly"],
                                          fetch_url=lambda url: "", fetch_sitemap=lambda: "", delay=lambda: None)
                # An empty sitemap is a failure (exit 2) once the site is visited; skipping is exit 0.
                self.assertEqual(code, 2 if visits else 0)
                self.assertEqual("check:" in out.getvalue(), visits)


if __name__ == "__main__":
    unittest.main()
