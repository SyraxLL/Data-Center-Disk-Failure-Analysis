"""Clean a day's observations with pandas and save one Parquet file per date."""
import pandas as pd

from source_data import find_files, load_file


# Exact matches from the vendor documents listed in cleaning_report.md.
MODEL_BRANDS = {"WUH721816ALE6L4": "WDC", "SSDSCKKB240GZR": "Intel", "SSDSCKKB480G8R": "Intel"}


def brand_labels(models):
    prefixes = {"ST": "Seagate", "SEAGATE": "Seagate", "HGST": "HGST", "HITACHI": "Hitachi",
                "WDC": "WDC", "WD": "WDC", "TOSHIBA": "Toshiba", "CT": "Crucial",
                "MTFDDAV": "Micron", "MICRON": "Micron", "SAMSUNG": "Samsung"}
    names = models.drop_duplicates()
    prefix = names.str.extract(r"^([A-Z]+)", expand=False)
    labels = names.map(MODEL_BRANDS).fillna(prefix.map(prefixes))
    # BOSS reports a logical boot device. Its name cannot identify the SSDs inside it.
    labels = labels.mask(names.eq("DELLBOSS VD"), "Dell BOSS (virtual)")
    return models.map(dict(zip(names, labels))).fillna("Unknown").astype("string[pyarrow]")


def clean(raw, day, failed):
    steps = []

    def record(step, count, rule):
        steps.append({"step": step, "rows": int(count), "decision": rule})

    df = raw.copy(deep=False)
    df["serial_number"] = raw.serial_number.str.strip()
    record("Leading zeros", df.serial_number.str.startswith("0").sum(), "Keep identifiers as text.")
    model = raw.model.str.strip().str.replace(r"\s+", " ", regex=True)
    record("Model spacing", model.ne(raw.model).sum(), "Trim and collapse spaces.")
    df["model"] = model.str.upper()
    record("Model case", df.model.ne(model).sum(), "Group model labels in uppercase.")

    dates = pd.to_datetime(raw.date, format="%Y-%m-%d", errors="coerce")
    flag = pd.to_numeric(raw.failure, errors="coerce")
    invalid = (dates.ne(pd.Timestamp(day)) | ~flag.isin([0, 1]) |
               df.serial_number.eq("") | df.model.eq(""))
    record("Invalid core fields", invalid.sum(), "Exclude invalid IDs, models, flags and dates that disagree with the file.")
    df = df.loc[~invalid].copy()
    df["date"] = dates.loc[df.index]
    df["failure"] = flag.loc[df.index].astype("int8")

    replay = df.duplicated()
    record("Identical repeats", replay.sum(), "Keep one copy if all eight working fields agree.")
    df = df.loc[~replay].copy()
    conflict = df.duplicated("serial_number", keep=False)
    record("Conflicting drive-days", conflict.sum(), "Exclude all versions of a conflicting daily ID.")
    df = df.loc[~conflict].copy()
    if df.empty:
        raise ValueError(f"No valid observations in {day}.csv.")
    # Files are sorted by date. A first failure still contributes one drive-day.
    df["after_failure"] = df.serial_number.isin(failed)
    record("After first failure", df.after_failure.sum(), "Keep in Parquet, exclude from first-failure comparisons.")
    failed.update(df.loc[df.failure.eq(1), "serial_number"].unique())

    capacity = pd.to_numeric(df.capacity_bytes, errors="coerce")
    capacity = capacity.where(capacity.gt(0) & capacity.mod(1).eq(0) & capacity.lt(2**63))
    df["capacity_bytes"] = capacity.astype("Int64")
    df["capacity_tb"] = (capacity / 10**12).round(2).astype("Float64")
    record("Unknown capacity", capacity.isna().sum(), "Leave unreadable, fractional or nonpositive byte counts unknown.")
    record("Decimal TB", capacity.count(), "Convert valid bytes to decimal TB. Keep every size.")

    hours = pd.to_numeric(df.smart_9_raw, errors="coerce")
    temp = pd.to_numeric(df.smart_194_raw, errors="coerce")
    pending = pd.to_numeric(df.smart_197_raw, errors="coerce")
    df["hours"] = hours.where(hours.between(0, 1_000_000)).astype("Float64")
    df["temperature"] = temp.where(temp.between(-40, 100)).astype("Float64")
    valid = pending.ge(0) & pending.mod(1).eq(0) & pending.lt(2**63)
    df["pending"] = pending.where(valid).astype("Int64")
    record("Missing or invalid hours", df.hours.isna().sum(), "Leave unknown hours out of the hour groups.")
    record("Recorded zero hours", df.hours.eq(0).sum(), "Keep measured zeros in the lowest band.")
    record("Missing or suspect SMART 194", df.temperature.isna().sum(), "Keep missing or implausible readings unknown.")
    record("Missing or suspect SMART 197", df.pending.isna().sum(), "Separate missing readings from recorded zero.")
    record("Recorded zero SMART 197", df.pending.eq(0).sum(), "Count an explicit zero as measured.")

    df["brand"] = brand_labels(df.model)
    record("Exact model matches", df.model.isin(MODEL_BRANDS).sum(), "Use documented model codes for WDC and Intel.")
    record("Dell BOSS virtual devices", df.brand.eq("Dell BOSS (virtual)").sum(), "Keep in overall totals. Show separately from physical brands.")
    record("Unmapped brands", df.brand.eq("Unknown").sum(), "Report unresolved labels separately without guessing.")

    assert len(df) + invalid.sum() + replay.sum() + conflict.sum() == len(raw)
    assert df.serial_number.is_unique
    return df.drop(columns=["smart_9_raw", "smart_194_raw", "smart_197_raw"]), pd.DataFrame(steps)


def prepare(source, output):
    files = find_files(source)
    folder = output / "cleaned"
    folder.mkdir()
    failed = set()
    logs, profiles, inventory = [], [], []
    for number, (day, file) in enumerate(files.items(), 1):
        print(f"Reading {day}.csv ({number}/{len(files)})", flush=True)
        raw, profile = load_file(*file)
        df, log = clean(raw, day, failed)
        profiles.append(profile)
        logs.append(log)
        inventory.append(dict(date=day, fields=len(profile), rows=len(raw), flags=raw.failure.eq("1").sum(),
                              cleaned=len(df), after_failure=df.after_failure.sum()))
        if number == 1:
            # Match examples by their original row index, even if a row was excluded.
            sample = raw.loc[df.index]
            examples = pd.concat([sample.head(1), sample[sample.model.str.contains("[a-z]")].head(1),
                                  sample[sample.smart_9_raw.eq("")].head(1), sample[sample.smart_9_raw.eq("0")].head(1),
                                  sample[sample.failure.eq("1")].head(1),
                                  sample.loc[df.model.isin(MODEL_BRANDS)].head(1)]).drop_duplicates()
            before = examples
            after = df.loc[examples.index]
        df.to_parquet(folder / f"{day}.parquet", engine="pyarrow", compression="zstd", index=False)

    steps = pd.concat(logs).groupby(["step", "decision"], sort=False).rows.sum().reset_index()
    fields = pd.concat(profiles).groupby("field", sort=False).agg(
        rows=("rows", "sum"), blanks=("blanks", "sum"), first_value=("first_value", "first")).reset_index()
    return {"files": pd.DataFrame(inventory), "steps": steps[["step", "rows", "decision"]],
            "fields": fields, "before": before, "after": after}
