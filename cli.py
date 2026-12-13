"""Build from original files, print the stored summary or download Backblaze Q4 2025."""
import argparse
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from zipfile import BadZipFile

import requests

from clean_data import prepare
from database import DB, build_database, read_table
from notifications import notify
from source_data import DATA, RAW, RESULTS, download


def write_report(folder, totals, steps):
    t = totals
    lines = ["# Cleaning results", "", "Source: Backblaze Drive Stats", "",
             f"{t['start']} to {t['end']} | Daily CSV files: {t['files']} | {t['columns']} distinct fields",
             f"\nAcross all original fields: {t['blanks']:,} blank cells, {t['empty_fields']} fully blank fields.",
             f"\nRaw rows: {t['raw_rows']:,}. Raw flags: {t['raw_flags']:,}. Missing dates: {t['gaps']}.",
             f"\nParquet rows: {t['cleaned']:,}. SQLite drive-days: {t['drive_days']:,}.",
             f"\n{t['failures']:,} first failures across {t['drives']:,} drives. "
             f"Rate per 100,000 drive-days: {t['per_100k']:.2f}.",
             "", "The checks overlap. Only exclusions reduce the row count.", "",
             "| Check | Rows | Decision |", "| --- | ---: | --- |"]
    for step, rows, decision in steps.itertuples(index=False, name=None):
        lines.append(f"| {step} | {rows:,} | {decision} |")
    (folder / "run_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(source=RAW):
    if Path(source).resolve().is_relative_to(RESULTS.resolve()):
        raise ValueError("Choose a source outside data/results. This folder is reserved for generated files.")
    DATA.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=DATA) as temp:
        stage = Path(temp) / "new"
        stage.mkdir()
        audit = prepare(source, stage)
        totals = build_database(stage, audit)
        write_report(stage, totals, audit["steps"])
        # Keep the previous output until the new database passes its checks.
        previous = Path(temp) / "previous"
        if RESULTS.exists():
            RESULTS.rename(previous)
        try:
            stage.rename(RESULTS)
        except OSError:
            if previous.exists():
                previous.rename(RESULTS)
            raise
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run", "summary", "download"])
    parser.add_argument("--source", type=Path, help="Daily CSV, ZIP or folder. Default: data/raw")
    parser.add_argument("--notify", action="store_true", help="Send a summary to NTFY_TOPIC after a successful run")
    args = parser.parse_args()
    if args.command != "run" and (args.source or args.notify):
        parser.error("--source and --notify require run")
    if args.command == "summary" and not DB.exists():
        parser.error("Run python cli.py run first.")
    try:
        if args.command == "download":
            download()
            return
        totals = run(args.source or RAW) if args.command == "run" else read_table("totals").iloc[0].to_dict()
        print(f"{totals['start']} to {totals['end']} | Files: {totals['files']} | Source fields: {totals['columns']}")
        print(f"Raw: {totals['raw_rows']:,}   Clean: {totals['cleaned']:,}")
        print(f"Drives: {totals['drives']:,}   Drive-days: {totals['drive_days']:,}")
        print(f"Failures: {totals['failures']:,}   Per 100,000 drive-days: {totals['per_100k']:.2f}")
        if args.notify:
            notify(totals)
            print("ntfy accepted the message.")
    except requests.RequestException:
        message = "Download failed." if args.command == "download" else "Analysis saved. Notification failed."
        parser.exit(1, message + " Check your connection.\n")
    except (OSError, ValueError, sqlite3.Error, BadZipFile) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    main()
