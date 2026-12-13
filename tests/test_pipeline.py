import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pandas as pd

import cli
from app import app
from clean_data import clean
from database import read_table, select_failures
from notifications import notify
from source_data import FIELDS, find_files, read_day


def sample():
    return pd.DataFrame([
        ["2025-10-01", "007", "WDC  a", "4000000000000", "1", "0", "30", "0"],
        ["2025-10-01", "008", "Micron B", "250000000000", "0", "", "", ""],
        ["2025-10-01", "009", "ST9", "-1", "0", "40", "28", "2"],
    ], columns=FIELDS, dtype="string[pyarrow]")


class PipelineTests(unittest.TestCase):
    def test_exact_model_codes_and_unknown_prefixes(self):
        raw = sample()
        raw["model"] = ["wuh721816ale6l4", "SSDSCKKB240GZR", "SSDSCKKB480G8R"]
        df, _ = clean(raw, "2025-10-01", set())
        self.assertEqual(df.brand.tolist(), ["WDC", "Intel", "Intel"])
        raw["model"] = ["WDC WUH721816ALE6L4", "WUH000", "SSDSCKKB000"]
        df, _ = clean(raw, "2025-10-01", set())
        self.assertEqual(df.brand.tolist(), ["WDC", "Unknown", "Unknown"])

    def test_separate_models_stay_in_totals(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            results = folder / "results"
            path = folder / "2025-10-01.csv"
            raw = sample()
            raw["model"] = ["DELLBOSS VD", "NEW MODEL", "WUH721816ALE6L4"]
            raw.to_csv(path, index=False)
            with patch.multiple(cli, DATA=folder, RESULTS=results), patch("database.DB", results / "drives.db"):
                totals = cli.run(path)
                self.assertEqual((totals["drive_days"], totals["failures"]), (3, 1))
                self.assertEqual(read_table("by_brand").drive_days.sum(), 3)
                for page in ["/?view=count", "/?view=rate"]:
                    html = app.test_client().get(page).get_data(as_text=True)
                    brand_section = html.split("<h3>By brand</h3>")[1].split("<h3>By capacity</h3>")[0]
                    self.assertIn("<details open>", brand_section)
                    self.assertIn("WDC", brand_section)
                    self.assertIn("Dell BOSS (virtual)", brand_section)
                    self.assertIn("Unknown", brand_section)
                    self.assertNotIn("Low sample", brand_section)

    def test_original_extra_columns_and_zero(self):
        raw = sample().assign(extra_field=["", "003", ""])
        data, profile = read_day(BytesIO(raw.to_csv(index=False).encode()))
        self.assertEqual(len(profile), 9)
        self.assertEqual(profile.iloc[-1].blanks, 2)
        self.assertEqual(data.loc[0, "serial_number"], "007")
        self.assertEqual(data.loc[0, "smart_9_raw"], "0")
        self.assertEqual(data.loc[1, "smart_9_raw"], "")

    def test_missing_optional_and_required_fields(self):
        raw = sample().drop(columns="smart_197_raw")
        data, _ = read_day(BytesIO(raw.to_csv(index=False).encode()))
        self.assertTrue(data.smart_197_raw.eq("").all())
        with self.assertRaisesRegex(ValueError, "serial_number"):
            read_day(BytesIO(raw.drop(columns="serial_number").to_csv(index=False).encode()))

    def test_units_spelling_and_unknowns(self):
        df, _ = clean(sample(), "2025-10-01", set())
        self.assertEqual(df.loc[0, "model"], "WDC A")
        self.assertEqual(df.loc[0, "hours"], 0)
        self.assertEqual(df.loc[0, "pending"], 0)
        self.assertEqual(df.loc[1, "brand"], "Micron")
        self.assertEqual(df.loc[1, "capacity_tb"], 0.25)
        self.assertTrue(pd.isna(df.loc[1, "hours"]))
        self.assertTrue(pd.isna(df.loc[1, "pending"]))
        self.assertTrue(pd.isna(df.loc[2, "capacity_tb"]))

    def test_invalid_measurements(self):
        raw = sample()
        raw.loc[0, ["smart_9_raw", "smart_194_raw", "smart_197_raw"]] = ["-2", "999", "1.5"]
        df, _ = clean(raw, "2025-10-01", set())
        self.assertTrue(df.loc[0, ["hours", "temperature", "pending"]].isna().all())
        self.assertEqual(len(df), 3)

    def test_invalid_date_and_flag(self):
        raw = sample()
        raw.loc[0, "date"] = "2025-10-02"
        raw.loc[1, "failure"] = "invalid"
        df, _ = clean(raw, "2025-10-01", set())
        self.assertEqual(df.serial_number.tolist(), ["009"])

    def test_identical_rows_and_conflicts(self):
        raw = sample()
        copies = raw.iloc[:2].copy()
        copies.loc[1, "failure"] = "1"
        df, _ = clean(pd.concat([raw, copies], ignore_index=True), "2025-10-01", set())
        self.assertEqual(df.serial_number.tolist(), ["007", "009"])

    def test_duplicate_date_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / "2025-10-01.csv").touch()
            with ZipFile(path / "data.zip", "w") as z:
                z.writestr("nested/2025-10-01.csv", "date")
            with self.assertRaisesRegex(ValueError, "Two files"):
                find_files(path)

    def test_single_csv_no_flags_and_rerun(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            results = folder / "results"
            path = folder / "2025-10-01.csv"
            sample().assign(failure=0).to_csv(path, index=False)
            with patch.multiple(cli, DATA=folder, RESULTS=results), patch("database.DB", results / "drives.db"):
                self.assertEqual(cli.run(path)["failures"], 0)
                self.assertEqual(cli.run(path)["drive_days"], 3)
                self.assertEqual(app.test_client().get("/").status_code, 200)
                with self.assertRaises(ValueError):
                    cli.run(folder / "absent")
                self.assertEqual(len(read_table("observations")), 3)

    def test_zip_days_sorted_across_months_and_dashboard(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            results = folder / "results"
            path = folder / "daily.zip"
            with ZipFile(path, "w") as z:
                z.writestr("quarter/2025-11-01.csv", sample().assign(date="2025-11-01").to_csv(index=False))
                z.writestr("quarter/2025-10-01.csv", sample().to_csv(index=False))
            original = path.read_bytes()
            with patch.multiple(cli, DATA=folder, RESULTS=results), patch("database.DB", results / "drives.db"):
                totals = cli.run(path)
                self.assertEqual(totals["raw_rows"], 6)
                self.assertEqual(totals["drive_days"], 5)
                self.assertEqual(totals["failures"], 1)
                self.assertEqual(totals["gaps"], 30)
                self.assertEqual(len(select_failures(results)), 1)
                self.assertEqual(totals["per_100k"], 20000)
                self.assertTrue(pd.isna(read_table("daily").loc[1, "failures"]))
                self.assertEqual(read_table("daily").iloc[-1].failures, 0)
                self.assertEqual(read_table("by_hours").drive_days.sum(), 3)
                self.assertEqual(read_table("by_pending").drive_days.sum(), 5)
                client = app.test_client()
                self.assertIn(b"007", client.get("/pipeline").data)
                self.assertEqual(client.get("/?view=count").data.count(b"data:image/png"), 4)
                self.assertTrue((results / "run_report.md").exists())
            self.assertEqual(original, path.read_bytes())

    @patch.dict("os.environ", {"NTFY_TOPIC": "bad/topic"})
    @patch("notifications.requests.post")
    def test_invalid_topic(self, post):
        with self.assertRaises(ValueError):
            notify({})
        post.assert_not_called()

    @patch.dict("os.environ", {"NTFY_TOPIC": "example-test"})
    @patch("notifications.requests.post")
    def test_single_message(self, post):
        notify(dict(start="2025-10-01", end="2025-11-01", raw_rows=6, drive_days=5,
                    drives=3, failures=1, per_100k=20000))
        post.assert_called_once()
        post.return_value.raise_for_status.assert_called_once()
        self.assertIn(b"2025-11-01", post.call_args.kwargs["data"])


if __name__ == "__main__":
    unittest.main()
