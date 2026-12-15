"""Read unmodified Backblaze daily CSVs or quarterly ZIPs, one date at a time."""
from hashlib import sha256
from pathlib import Path
import re
from zipfile import ZipFile

import pandas as pd
import pyarrow as pa
import pyarrow.csv as csv
import requests

DATA = Path(__file__).resolve().parent / "data"
RAW = DATA / "raw"
RESULTS = DATA / "results"
URL = "https://f001.backblazeb2.com/file/Backblaze-Hard-Drive-Data/data_Q4_2025.zip"
CHECKSUM = "57d0667cc03f23f16ded693e1e83e1ed28b7ea42d54b88d221734f5926030cb5"
FIELDS = ["date", "serial_number", "model", "capacity_bytes", "failure",
          "smart_9_raw", "smart_194_raw", "smart_197_raw"]


def download():
    RAW.mkdir(parents=True, exist_ok=True)
    target = RAW / "data_Q4_2025.zip"
    if target.exists():
        raise ValueError(f"{target.name} already exists. Use run to analyze it.")
    tmp = target.with_suffix(".part")
    digest = sha256()
    try:
        print("Downloading the original Q4 2025 archive (about 1.16 GB)...", flush=True)
        with requests.get(URL, stream=True, timeout=(15, 120)) as response:
            response.raise_for_status()
            with tmp.open("wb") as file:
                for block in response.iter_content(1024 * 1024):
                    digest.update(block)
                    file.write(block)
        if digest.hexdigest() != CHECKSUM:
            raise ValueError("The download differs from the verified Q4 2025 archive.")
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    print(f"Verified {target}. Now run python app.py or python cli.py run.")


def find_files(source):
    source = Path(source)
    if not source.exists():
        raise ValueError(f"Source not found: {source}")
    paths = source.rglob("*") if source.is_dir() else [source]
    files = {}
    for path in paths:
        if not path.is_file() or "__MACOSX" in path.parts:
            continue
        if path.suffix.lower() == ".zip":
            with ZipFile(path) as archive:
                names = archive.namelist()
        else:
            names = [path.name]
        for name in names:
            if "__MACOSX" in name or not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.csv", Path(name).name, re.I):
                continue
            day = Path(name).stem
            pd.to_datetime(day, format="%Y-%m-%d", errors="raise")
            if day in files:
                raise ValueError(f"Two files cover {day}. Use the ZIP or its extracted CSVs only.")
            files[day] = (path, name)
    if not files:
        raise ValueError("Add original YYYY-MM-DD.csv files or a Backblaze ZIP to data/raw, "
                         "or use python cli.py download first.")
    return dict(sorted(files.items()))


def read_day(stream):
    # Read every field as text. Only an empty cell counts as missing at this stage.
    names = pd.read_csv(stream, nrows=0).columns
    stream.seek(0)
    missing = set(FIELDS[:-1]) - set(names)
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(sorted(missing))}")
    options = csv.ConvertOptions(column_types=dict.fromkeys(names, pa.string()),
                                 strings_can_be_null=True, null_values=[""])
    table = csv.read_csv(stream, convert_options=options)
    full = table.to_pandas(types_mapper=pd.ArrowDtype)
    if full.empty:
        raise ValueError("Empty daily CSV.")
    # Count blanks in ALL original columns before choosing the analysis fields.
    profile = full.isna().sum().rename("blanks").to_frame()
    profile["rows"] = len(full)
    profile["first_value"] = full.iloc[0].astype("string").fillna("")
    profile.index.name = "field"
    # Older releases can lack SMART 197. Keep it unknown if absent.
    raw = full.reindex(columns=FIELDS).astype("string[pyarrow]").fillna("")
    return raw, profile.reset_index()


def load_file(path, name):
    if path.suffix.lower() == ".zip":
        with ZipFile(path) as archive, archive.open(name) as stream:
            return read_day(stream)
    with path.open("rb") as stream:
        return read_day(stream)
