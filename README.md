# Data Center Disk Failure Analysis

Do more recorded failures always mean a higher failure rate? We compared disk groups using **observed drive-days**, then checked how missing sensor values change the comparison.

The program starts from original [Backblaze Drive Stats](https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data) daily CSV files or an original quarterly ZIP. It processes each date in order, reads every column and counts blanks before selecting eight analysis fields. No manually reduced or sample file is required. It includes all drive capacities.

## Start on Windows, macOS or Linux

Use a 64-bit Python environment. We tested Python 3.12. Open a terminal in the directory with `app.py`. A virtual environment is recommended.

```sh
python -m pip install -r requirements.txt
```

### If you already have the original files

Pass your existing directory directly. Replace the example path with yours. You can also pass a single daily CSV or an original ZIP.

```powershell
python cli.py run --source "C:\Users\Student\Downloads\data_Q4_2025"
python app.py
```

Alternatively, put the original ZIP **or** daily CSV files in `data/raw/` and start `python app.py`. On the first launch, the app builds its database from that folder. Later launches reuse the saved results. After changing input files, stop Flask with Ctrl+C and run `python cli.py run` again, adding `--source` if the files are outside the project.

The program searches subfolders for daily filenames like `2025-10-01.csv` and opens ZIP members without extracting them. Two copies of a date cause a clear error. Keep a ZIP and its extracted copies in separate locations. Every date found in the chosen input is processed.

### If you need the original data

```sh
python cli.py download
python cli.py run
python app.py
```

The download command retrieves the full [Backblaze Q4 2025 ZIP](https://f001.backblazeb2.com/file/Backblaze-Hard-Drive-Data/data_Q4_2025.zip) and verifies its SHA-256 before placing it in `data/raw/`. The course repository contains the code and instructions. It excludes the large source archive and generated outputs.

The archive is about 1.16 GB. It contains 92 daily CSV files totaling about 12.18 GB uncompressed. Leave the archive zipped to save space. For this quarter, allow about 5 GB of free working space including the ZIP and a second build. We recommend 8 GB of RAM or more. The first build can take several minutes and prints its progress by date.

### Open the app

Open [Dashboard](http://127.0.0.1:5000/) after Flask starts.

- Switch between failure counts and rates. Expand the brand, capacity, hours and SMART 197 tables to inspect denominators.
- Open [Data pipeline](http://127.0.0.1:5000/pipeline) to see the complete field inventory, the first source values, blank counts, each daily file, the cleaning checks, paired examples, Parquet and database totals.
- A date with no file creates a gap in the daily series. An observed day can have zero failures.

### Other terminal commands

```sh
python cli.py summary
python -m unittest discover -s tests -v
```

The summary uses SQLite. Tests create temporary data and mock the notification request. They work offline.

To send one optional notification, subscribe to a long random topic on ntfy.sh. Set `NTFY_TOPIC` in the terminal. Use `$env:NTFY_TOPIC = "your-random-topic"` in PowerShell or `export NTFY_TOPIC="your-random-topic"` in a Unix shell. Then use `python cli.py run --notify` with your usual source option. Only this explicit flag sends a message. It contains aggregate results without serial numbers. A public topic may be readable by others who know its name. Keep the real topic out of the repository.

## Interpreting drive brands

We use documented model codes and common brand prefixes. The [cleaning report](cleaning_report.md) lists the source for each of the four labels that needed a second look. For Q4 2025, the brand chart includes the verified WDC and Intel models. Intel appears only in the count view and table because it has 184 drive-days. The Dell BOSS device name identifies a virtual boot device. It cannot tell us which physical SSD brand is behind it. Its observations remain in the totals and the dashboard explains them below the chart. A unique drive means a distinct reported serial number.

If you ran an earlier version, rebuild with `python cli.py run --source "path/to/your/original/ZIP/or/folder"` before starting Flask. The old SQLite and Parquet output still contains the old labels.

## What we found

These values come from real input files. The dashboard and the generated run report use whichever files you supply.

| Original input | Daily files | Drive-days | Distinct drives | First failures | Per 100,000 drive-days |
| --- | ---: | ---: | ---: | ---: | ---: |
| October 2025 CSV folder | 31 | 10,348,017 | 337,494 | 467 | 4.51 |
| Entire Q4 2025 ZIP | 92 | 30,941,708 | 341,664 | 945 | 3.05 |

October is part of Q4. Do not add those two results. The full quarter is the reference for the cleaning report and presentation.

In Q4, 16 TB drives recorded 222 failures over 10,643,154 drive-days. The 14 TB group recorded 143 over 5,441,318. Dividing failures by drive-days reverses their order. The 14 TB rate is 2.63 per 100,000 drive-days and the 16 TB rate is 2.09. Capacity, model, age and workload can vary together. These data describe one observed period and cannot predict an individual drive's future.

The 10,000 drive-day threshold only affects displayed group rates. All observations remain in totals. The brand chart compares identified brands only. Our all-capacity, first-observed-failure analysis uses its own population and rate definition. Do not compare it directly to an annualized fleet report.

## Project files

| File or directory | What it does |
| --- | --- |
| `data/raw/` | Optional input directory for unchanged daily files and ZIPs. |
| `source_data.py` | Downloads the official quarter on request, discovers files, checks dates and headers, reads every field as text with PyArrow, then profiles all columns in pandas. |
| `clean_data.py` | Validates each date, cleans the eight selected fields, keeps zero separate from missing, flags later observations, and writes daily Parquet files. |
| `database.py` | Uses Polars lazy filters and column selection, stores observations and summaries in SQLite, and verifies counts. |
| `analysis.py` | Computes grouped exposure, first failure counts, rates and daily coverage in pandas. |
| `charts.py` | Builds Matplotlib bars, a calendar line and a histogram in memory. NumPy supplies bin edges. |
| `app.py` | Serves the dashboard and pipeline on localhost using Flask. |
| `templates/` | Shared navigation in `base.html`, charts in `dashboard.html` and the audit trail in `pipeline.html`. |
| `static/style.css` | Basic layout and scrollable tables. |
| `cli.py` | Runs the pipeline, prints totals and writes a report for the current input. |
| `notifications.py` | Posts an optional summary using requests and ntfy. |
| `tests/test_pipeline.py` | Small automated tests for file reading, cleaning, SQLite, routes and mocked notifications. |
| `cleaning_report.md` | Decisions and examples from the original quarter. |
| `contributions/` | Five assignments. Each person records their actual work and commit links before submission. |
| `requirements.txt`, `.gitignore` | Python dependencies and exclusions for local data, caches and generated files. |

## Generated results

Reserve `data/results/` for generated output. A successful rebuild replaces this directory. The source directory must remain separate.

- `cleaned/YYYY-MM-DD.parquet` retains validated records and the first-failure marker for each date.
- `drives.db` contains `observations`, `totals`, `daily`, `by_brand`, `by_capacity`, `by_hours`, `by_pending`, `failed_hours`, `files`, `fields`, `steps`, `before` and `after`.
- `run_report.md` reports the counts and cleaning decisions for the actual run.

Open the database in DB Browser for SQLite and verify the comparison independently.

```sql
SELECT capacity_tb, COUNT(*) AS drive_days, SUM(failure) AS events,
       ROUND(100000.0 * SUM(failure) / COUNT(*), 2) AS rate
FROM observations
WHERE capacity_tb IN (14, 16)
GROUP BY capacity_tb;
```

## Team

| Member | Student ID | GitHub | Assigned area |
| --- | --- | --- | --- |
| Nader Ochen | 2309116429 | Nader-och | Original files, Parquet selection and SQLite |
| Taha Yağız Kalender | 2409111054 | Taha-1-K | Flask, templates and CSS |
| Berivan Ertuğrul | 2409111006 | Berivanertugrul | CLI and statistics |
| Ali Emre Erginler | 2409111007 | Aiemreer | Charts and ntfy |
| Muhammed Mustafa Adsan | 2409011010 | SyraxLL | Cleaning, validation and report |

Data supplied by Backblaze. Follow the [source terms](https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data), credit Backblaze and do not sell the underlying data. This is an independent class analysis.
