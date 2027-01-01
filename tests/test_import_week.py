"""Integration checks on fictional daily totals. No model or remote services."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from selfcheck.data import Stop, load_days, load_plan
from selfcheck.import_week import import_week, mapping, normalize

SAMPLE = Path(__file__).resolve().parents[1] / "sample"
PLAN = SAMPLE / "experiment.json"
TODAY = date(2026, 12, 21)


class ImportWeekTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "reports"
        self.source = Path(folder.name) / "source.csv"
        self.config = Path(folder.name) / "config.json"
        self.export = (SAMPLE / "export.csv").read_text()
        self.cfg = json.loads((SAMPLE / "mapping.json").read_text())
        self.source.write_text(self.export)
        self.config.write_text(json.dumps(self.cfg))

    def ingest(self, today=TODAY):
        return import_week(PLAN, self.config, self.source, self.out, today)

    def test_same_totals_and_verdict_without_model(self):
        plan = load_plan(PLAN)
        rows = normalize(self.source, plan, mapping(self.config, plan))
        self.assertEqual(rows, load_days(SAMPLE / "daily.csv", plan))
        path, created = self.ingest()
        self.assertTrue(created)
        self.assertEqual(path, self.out / "buy-again-v1" / "2026-12-20.md")
        self.assertIn("Stop and look", path.read_text())
        self.assertIn("143 ms", path.read_text())
        if os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o077, 0)

    def test_retry_reordered_input(self):
        path, _ = self.ingest()
        rows = self.export.splitlines()
        rows = [rows[0], *reversed(rows[1:])]
        self.source.write_text("\n".join(",".join(reversed(r.split(","))) for r in rows))
        self.assertEqual(self.ingest(), (path, False))

    def test_same_rounded_result_cannot_hide_changed_data(self):
        path, _ = self.ingest()
        saved = path.read_bytes()
        self.source.write_text(self.export.replace(",1148,", ",1149,"))
        with self.assertRaisesRegex(Stop, "Existing report differs"):
            self.ingest()
        self.assertEqual(saved, path.read_bytes())

    def test_failed_publish_then_retry(self):
        with patch("selfcheck.import_week.os.link", side_effect=OSError):
            with self.assertRaises(OSError):
                self.ingest()
        self.assertFalse(any(p.is_file() for p in self.out.rglob("*")))
        self.assertTrue(self.ingest()[1])

    def test_concurrent_duplicate(self):
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: self.ingest(), range(2)))
        self.assertEqual(sum(created for _, created in results), 1)
        self.assertEqual(len(list(self.out.rglob("*.md"))), 1)

    def test_bad_input_never_creates_report(self):
        for bad in (
            self.export.replace("avg_ms", "unknown"),
            self.export.replace("avg_ms", "adds"),
            self.export.replace("avg_ms", "avg_ms,extra"),
            self.export.replace(",B,", ",C,"),
            self.export.replace(",1148,", ",1148.5,"),
            self.export.replace(",1130,", ",nan,"),
            self.export.replace(",1148,", ",99999,"),
            self.export.replace("2026-12-07", "2026-12-08"),
            self.export.replace("2026-12-07", "2026-12-07T23:59:00"),
            self.export.rsplit("\n", 2)[0],
            self.export + self.export.splitlines()[1] + "\n",
        ):
            with self.subTest(row=bad[:90]):
                self.source.write_text(bad)
                with self.assertRaises(Stop):
                    self.ingest()
                self.assertFalse(self.out.exists())

    def test_bad_mapping(self):
        for bad in (
            dict(self.cfg, experiment_id="../oops"),
            dict(self.cfg, groups={"A": "shelf", "B": "shelf"}),
            dict(self.cfg, columns=dict(self.cfg["columns"], orders="adds")),
            dict(self.cfg, extra=1),
        ):
            self.config.write_text(json.dumps(bad))
            with self.assertRaises(Stop):
                self.ingest()
        self.config.write_text('{"columns": {}, "columns": {}}')
        with self.assertRaisesRegex(Stop, "Duplicate keys"):
            self.ingest()

    def test_explicit_cutoff(self):
        for day in (19, 20, 22, 26):
            with self.assertRaises(Stop):
                self.ingest(date(2026, 12, day))

    def test_independent_experiment_ids(self):
        first, _ = self.ingest()
        self.config.write_text(json.dumps(dict(self.cfg, experiment_id="buy-again-v2")))
        second, _ = self.ingest()
        self.assertNotEqual(first, second)
