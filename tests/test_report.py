import copy
import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from selfcheck.data import Stop, check_ready, finished_days, load_days, load_plan
from selfcheck.facts import Fact, build_facts, verdict
from selfcheck.model import ModelError, complete_json
from selfcheck.reader import load_log, problems_in
from selfcheck.report import run

ROOT = Path(__file__).parent.parent / "sample"
PLAN, DATA, LOG = ROOT / "experiment.json", ROOT / "daily.csv", ROOT / "team-log.md"
LAST, TODAY = date(2026, 12, 20), date(2026, 12, 21)
GOOD = {"look_at": ["L2"], "question": "Would smaller photos bring the page load gap back?"}


def fact(now, before, limit, at_least, guardrail=True, decimals=2, unit="points"):
    return Fact("order rate gap", guardrail, unit, decimals, now, before, limit, at_least)


class Base(unittest.TestCase):
    def setUp(self):
        self.plan = load_plan(PLAN)
        self.rows = load_days(DATA, self.plan)
        self.log, _ = load_log(LOG, LAST)
        self.facts = build_facts(self.rows, self.plan, LAST)

    def stops(self, text, call, *args):
        with self.assertRaises(Stop) as caught:
            call(*args)
        self.assertIn(text, str(caught.exception))


class Plan(Base):
    def test_typos_stop_the_run(self):
        def edit(**changes):
            return lambda p: p["metrics"][2].update(changes)
        cases = [(edit(at_least="false"), "without quotes"), (edit(type="Rate"), "rate or mean"),
                 (edit(compare="ctrl"), "goal or control"), (edit(limit="100"), "limit should be a number"),
                 (edit(limit=142.6), "more decimals"), (edit(decimals=True), "decimals should"), (edit(name="shelf add rate"), "same name"),
                 (lambda p: p.update(metrics=[]), "at least one metric"),
                 (lambda p: p.update(control_group="shelf"), "same name"),
                 (lambda p: p.pop("max_days_old"), "max_days_old")]
        for change, message in cases:
            with self.subTest(message), tempfile.TemporaryDirectory() as folder:
                plan, path = json.loads(PLAN.read_text()), Path(folder) / "p.json"
                change(plan)
                path.write_text(json.dumps(plan))
                self.stops(message, load_plan, path)
        self.stops("Can't open the plan", load_plan, "nope.json")


class Data(Base):
    def ready(self, today=TODAY, reported=None):
        return check_ready(self.rows, self.plan, today, reported)

    def test_sample_is_ready(self):
        self.assertEqual(self.ready(), LAST)
        self.assertEqual(self.ready(reported=date(2026, 12, 13)), LAST)

    def test_nothing_new_or_too_old(self):
        self.stops("Only 0 new days", self.ready, TODAY, LAST)
        self.stops("Only 6 new days", self.ready, TODAY, date(2026, 12, 14))
        self.stops("7 days ago", self.ready, date(2026, 12, 27))
        self.stops("after today", self.ready, date(2026, 12, 19))

    def test_missing_day_is_named(self):
        del self.rows[(date(2026, 12, 9), "no shelf")]
        self.stops("2026-12-09 (no shelf)", self.ready)

    def test_zeros_that_are_really_missing_data(self):
        for column in ("load_ms", "orders", "visitors"):
            self.setUp()
            self.rows[(date(2026, 12, 19), "shelf")][column] = 0
            self.stops(f"{column} is 0 for the shelf group on 2026-12-19", self.ready)

    def zero(self, column, groups, start, end=LAST):
        self.setUp()
        for (day, group), row in self.rows.items():
            if group in groups and start <= day <= end:
                row[column] = 0

    def test_a_column_that_stays_broken(self):
        for column in ("load_ms", "orders"):
            for groups in (("shelf",), ("no shelf",), ("shelf", "no shelf")):
                for start in (date(2026, 12, 7), date(2026, 12, 13)):
                    with self.subTest(column=column, groups=groups, start=start):
                        self.zero(column, groups, start)
                        if column == "orders" and len(groups) == 2 and start == date(2026, 12, 7):
                            self.stops("orders is 0 for the shelf group every day", self.ready)
                        else:
                            self.stops(f"{column} is 0", self.ready)

    def test_one_missing_day_in_a_small_average(self):
        for row in self.rows.values():
            row["load_ms"] /= 1000
        self.rows[(date(2026, 12, 19), "shelf")]["load_ms"] = 0
        self.stops("load_ms is 0", self.ready)

    def test_a_small_count_can_really_be_zero(self):
        for row in self.rows.values():
            row["support_contacts"] = 2
        self.rows[(date(2026, 12, 19), "shelf")]["support_contacts"] = 0
        self.assertEqual(self.ready(), LAST)

    def test_half_finished_day(self):
        for group in ("shelf", "no shelf"):
            row = self.rows[(LAST, group)]
            row.update({k: round(v * 0.02) for k, v in row.items() if k != "load_ms"})
        self.stops("half-finished export", self.ready)

    def test_today_is_left_out(self):
        self.assertNotIn(LAST, {day for day, _ in finished_days(self.rows, LAST)})
        self.assertEqual(len(finished_days(self.rows, TODAY)), 28)

    def test_uneven_split(self):
        for (_, group), row in self.rows.items():
            if group == "shelf":
                row["visitors"] *= 1.2
        self.stops("Fix the split", self.ready)

    def read(self, *lines, encoding="utf-8"):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "d.csv"
            path.write_text("\n".join(lines) + "\n", encoding=encoding)
            return load_days(path, self.plan)

    def test_bad_rows(self):
        head, first, *_ = DATA.read_text().splitlines()
        cells = first.split(",")
        for text, lines in {"unreadable": [first.replace("2026-12-07", "7 Dec")], "twice": [first, first],
                            "unknown group": [first.replace(",shelf,", ",other,")], "empty": [],
                            "negative": [first.rsplit(",", 1)[0] + ",-4"],
                            "more shelf_adds than visitors": [",".join(cells[:3] + ["999999"] + cells[4:])]}.items():
            with self.subTest(text):
                self.stops(text, self.read, head, *lines)
        self.stops("too many columns", self.read, head, first + ",5")
        self.stops("no column called orders", self.read, head.replace("orders", "sales"), first)

    def test_excel_file_and_extra_columns_are_fine(self):
        head, first, *_ = DATA.read_text().splitlines()
        self.assertEqual(len(self.read(head + ",note", first + ",busy day", encoding="utf-8-sig")), 1)

    def test_log(self):
        self.assertEqual([d for d, _ in self.log], ["2026-12-15", "2026-12-16", "2026-12-18"])
        self.assertEqual(load_log(None, LAST), ([], 0))
        self.stops("Can't open the team log", load_log, "nope.md", LAST)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log.md"
            path.write_text("# Log\n- 2026-12-13: a\n- 2026-12-12: b\n- 16 Dec 2026: c\n")
            self.assertEqual(load_log(path, LAST), ([("2026-12-13", "a")], 1))

    def test_files_in_the_wrong_format(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "file"
            for data in (b"PK\x03\x04\x14\x00\xff\xfe", "date,group\n".encode("utf-16"), "caf\xe9".encode("latin-1")):
                path.write_bytes(data)
                self.stops("CSV UTF-8", load_days, path, self.plan)
                self.stops("plain text", load_log, path, LAST)


class Maths(Base):
    def test_weekly_rate_by_hand(self):
        days = [LAST - timedelta(days=n) for n in range(7)]
        adds, visitors = (sum(self.rows[(d, "shelf")][c] for d in days) for c in ("shelf_adds", "visitors"))
        self.assertAlmostEqual(self.facts[0].now, 100 * adds / visitors, places=5)

    def test_busy_days_count_for_more(self):
        rows = copy.deepcopy(self.rows)
        for row in rows.values():
            row.update(visitors=100, shelf_adds=0)
        rows[(LAST, "shelf")].update(visitors=900, shelf_adds=90)
        self.assertEqual(build_facts(rows, self.plan, LAST)[0].now, 6.0)   # not 1.4, the average of daily rates

    def test_verdicts(self):
        load, adds = self.facts[2], self.facts[0]
        self.assertEqual(verdict(self.facts)[0], "Stop and look")
        load.now = 100                       # exactly at the limit is fine
        self.assertEqual(verdict(self.facts)[0], "On track")
        adds.now = 5.9
        self.assertEqual(verdict(self.facts)[0], "Not there yet")
        load.now = 101
        self.assertEqual([f.name for f in verdict(self.facts)[1]], ["page load gap", "shelf add rate"])

    def test_rounding_never_hides_a_crossed_limit(self):
        f = fact(100.4, 58, 100, at_least=False, decimals=0, unit="ms")
        self.assertFalse(f.ok)
        self.assertIn("100.4 ms this week, past its limit of 100 ms", f.sentence())

    def test_sentences_below_zero(self):
        self.assertEqual(fact(-0.35, -0.05, -0.2, True).sentence(),
                         "The order rate gap went from -0.05 points last week to -0.35 points this week, "
                         "past its limit of -0.20 points.")
        self.assertIn("inside its limit", fact(-0.15, -0.05, -0.2, True).sentence())
        self.assertIn("stayed at 0.00 points", fact(-0.001, 0.0, -0.2, True).sentence())


class Model(Base):
    def test_replies(self):
        self.assertEqual(problems_in(GOOD, self.log), [])
        self.assertEqual(problems_in({**GOOD, "look_at": []}, self.log), [])
        for picks in (["L9"], ["L1", "L1"], [{"id": "L1"}], "L1", ["L1", "L2", "L3"], None, [["L1"]]):
            self.assertIn("look_at", " ".join(problems_in({**GOOD, "look_at": picks}, self.log)), picks)
        for question in ("Why 143 ms?", "Why did it rise by fifteen points?", "Is it tenfold?", "Is it L2?", "Did it fall to zero?",
                         "Is it up by a third?"):
            self.assertIn("number", " ".join(problems_in({**GOOD, "question": question}, self.log)), question)
        for question in (None, 4, "Look at the photos.", "word " * 41 + "?"):
            self.assertIn("short question", " ".join(problems_in({**GOOD, "question": question}, self.log)))

    def go(self, folder, *replies, **kwargs):
        replies, self.prompts = list(replies), []

        def model(system, prompt, **_):
            self.prompts.append(prompt)
            reply = replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply, None
        return run(PLAN, DATA, LOG, folder, TODAY, model=model, **kwargs)

    def test_second_try_is_told_what_was_wrong(self):
        for bad in ({**GOOD, "look_at": ["L9"]}, ModelError("invalid JSON")):
            with tempfile.TemporaryDirectory() as folder:
                path, text, tries = self.go(folder, bad, GOOD)
                self.assertIn(tries[0][0], self.prompts[1])
                self.assertEqual(tries[1], [])
                self.assertEqual(str(path.relative_to(folder)), "buy-again-shelf/2026-12-20.md")
                self.assertIn('16 Dec 2026: "Switched the shelf to larger product photos."', text)

    def test_numbers_are_the_same_whatever_the_model_does(self):
        tops = set()
        for replies in ((GOOD,), (ModelError("no reply"),) * 2, ({}, {"question": "The load fell to 9 ms?"}),
                        (ModelError("no JSON in: 'The load fell to 9 ms?'"),) * 2):
            with tempfile.TemporaryDirectory() as folder:
                text = self.go(folder, *replies)[1]
                tops.add(text.split("group: ")[0])
                self.assertNotIn("9 ms?", text)
        self.assertEqual(len(tops), 1)
        self.assertIn("went from 58 ms last week to 143 ms this week, past its limit of 100 ms.", tops.pop())

    def test_bad_server_address_is_not_a_crash(self):
        for url in ("localhost/v1", "nonsense", "http://127.0.0.1:1/v1"):
            with self.assertRaises(ModelError):
                complete_json("s", "u", base_url=url, timeout=2)

    def test_same_week_twice_needs_redo(self):
        with tempfile.TemporaryDirectory() as folder:
            self.go(folder, GOOD)
            self.stops("Only 0 new days", self.go, folder, GOOD)
            self.go(folder, GOOD, redo=True)


if __name__ == "__main__":
    unittest.main()
