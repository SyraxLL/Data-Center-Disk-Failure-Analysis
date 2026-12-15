"""Read selected rows and fields from Parquet. Store the dashboard data in SQLite."""
from contextlib import closing
import sqlite3

import pandas as pd
import polars as pl

from analysis import calendar, combine, day_groups
from source_data import RESULTS

DB = RESULTS / "drives.db"


def select_drives(path):
    return (pl.scan_parquet(path)
            .filter(~pl.col("after_failure"))
            .select("date", "serial_number", "brand", "capacity_tb", "failure", "hours", "temperature", "pending")
            .collect().to_pandas())


def select_failures(folder):
    # The histogram only needs the first failure row and two fields.
    return (pl.scan_parquet(folder / "cleaned" / "*.parquet")
            .filter((pl.col("failure") == 1) & ~pl.col("after_failure"))
            .select("serial_number", "hours")
            .collect().to_pandas())


def build_database(folder, audit):
    ids = set()
    grouped = {"by_brand": [], "by_capacity": [], "by_hours": [], "by_pending": []}
    daily = []
    files = audit["files"]
    with closing(sqlite3.connect(folder / "drives.db")) as db:
        for path in sorted((folder / "cleaned").glob("*.parquet")):
            data = select_drives(path)
            print(f"Loading {path.stem} into SQLite", flush=True)
            ids.update(data.serial_number.unique())
            daily.append(dict(date=pd.Timestamp(path.stem), drive_days=len(data),
                              failures=int(data.failure.sum()), hours_seen=data.hours.count(),
                              temperatures_seen=data.temperature.count(), pending_seen=data.pending.count()))
            for name, summary in day_groups(data).items():
                grouped[name].append(summary)
            data["date"] = path.stem
            data.to_sql("observations", db, index=False, if_exists="append", chunksize=20_000)

        failed = select_failures(folder)
        assert failed.serial_number.is_unique
        daily = calendar(daily)
        days = int(daily.drive_days.sum())
        stored = db.execute("SELECT COUNT(*), SUM(failure) FROM observations").fetchone()
        assert stored == (days, len(failed))
        assert days + files.after_failure.sum() == files.cleaned.sum()
        fields = audit["fields"]
        totals = dict(start=files.date.min(), end=files.date.max(), files=len(files),
                      raw_rows=int(files.rows.sum()), raw_flags=int(files["flags"].sum()),
                      cleaned=int(files.cleaned.sum()), columns=len(fields),
                      empty_fields=int(fields.blanks.eq(fields.rows).sum()), blanks=int(fields.blanks.sum()),
                      drive_days=days, drives=len(ids), failures=len(failed), per_100k=len(failed) * 100_000 / days,
                      hours_seen=int(daily.hours_seen.sum()), temperatures_seen=int(daily.temperatures_seen.sum()),
                      pending_seen=int(daily.pending_seen.sum()), gaps=len(daily)-len(files))
        for name, frames in grouped.items():
            combine(frames).to_sql(name, db, index=False)
        for name, table in audit.items():
            table.to_sql(name, db, index=False)
        daily.to_sql("daily", db, index=False)
        failed[["hours"]].dropna().to_sql("failed_hours", db, index=False)
        pd.DataFrame([totals]).to_sql("totals", db, index=False)
    return totals


def read_table(name):
    # Only application constants are passed here.
    with closing(sqlite3.connect(DB)) as db:
        return pd.read_sql_query(f'SELECT * FROM "{name}"', db)
