# Cleaning report for the original Backblaze Q4 2025 archive

## Source and question

How does the ranking of drive groups change when we account for the time each disk was observed? We also asked what would happen if we treated a missing sensor reading as a measured zero.

We started with the original [Backblaze Drive Stats](https://www.backblaze.com/cloud-storage/resources/hard-drive-test-data) [Q4 2025 ZIP](https://f001.backblazeb2.com/file/Backblaze-Hard-Drive-Data/data_Q4_2025.zip). Its SHA-256 is `57d0667cc03f23f16ded693e1e83e1ed28b7ea42d54b88d221734f5926030cb5`. No edited or sampled input is necessary. The archive held 92 daily files, 197 columns each and 30,941,708 rows. It includes every date from October 1 through December 31.

The examples and counts below describe the full quarter. For a different source, run the project and open `data/results/run_report.md` or the Data pipeline page. Checks can overlap.

## 1. Check the entire original input

Reading a 12.18 GB uncompressed quarter at once would use unnecessary memory. We open one original CSV stream at a time in date order. A duplicate date in a ZIP and an extracted folder could double a day's weight, so the file check stops and names the date.

```python
options = csv.ConvertOptions(column_types=dict.fromkeys(names, pa.string()),
                             strings_can_be_null=True, null_values=[""])
table = csv.read_csv(stream, convert_options=options)
full = table.to_pandas(types_mapper=pd.ArrowDtype)
profile = full.isna().sum().rename("blanks").to_frame()
```

PyArrow reads every field as text. Pandas profiles all columns before we select fields for analysis. Across **6,095,516,476 cells**, there were **4,367,935,220 blanks** (71.7%). Twenty fields were blank throughout the quarter, including `smart_15_raw`. A full-table `dropna()` would leave zero rows. Some models simply do not report certain readings.

We keep a field inventory with counts and the first value for each original column. The application then selects `date`, `serial_number`, `model`, `capacity_bytes`, `failure`, `smart_9_raw`, `smart_194_raw` and `smart_197_raw`. These eight fields identify drives, define observation time and support the sensor comparisons. No file, date, drive size or random sample is selected by hand.

## 2. Preserve drive identity

There were 2,576 observations whose serial started with zero. Reading IDs as numbers could change them. We keep the original case of the serial and trim surrounding whitespace.

```python
df["serial_number"] = raw.serial_number.str.strip()
model = raw.model.str.strip().str.replace(r"\s+", " ", regex=True)
df["model"] = model.str.upper()
```

The spacing rule changed zero model names. Uppercase normalization changed the labels on 183,524 rows. For example, serial `7LZ021LA` on October 1 had the model label `Seagate BarraCuda SSD ZA250CM10002`. Its standardized label begins with `SEAGATE`, so we can use the same prefix lookup for mixed-case reports. This is a formatting choice. The original labels remain available in the CSVs.

## 3. Validate the date, flag and daily key

A serial may appear on 92 dates. Removing repeated serials across the quarter would destroy the denominator.

```python
dates = pd.to_datetime(raw.date, format="%Y-%m-%d", errors="coerce")
flag = pd.to_numeric(raw.failure, errors="coerce")
invalid = (dates.ne(pd.Timestamp(day)) | ~flag.isin([0, 1]) |
           df.serial_number.eq("") | df.model.eq(""))
```

Each row must match the date in its filename and have a model, an ID and a 0 or 1 flag. Inside that date we check exact repeats with `df.duplicated()`, then competing versions with `df.duplicated("serial_number", keep=False)`. We keep one copy of a replay. If values disagree, we exclude all competing versions because we have no reliable version order.

The quarter had **0 invalid core rows, 0 identical repeats and 0 conflicts**. These are preventive checks tested with isolated examples. We did not insert errors in the source to increase the cleaning count.

## 4. Mark days after a first failure

A drive-day is one disk observed on one date. For a first-failure comparison, the event day belongs in the denominator. Any later observations of the same disk remain in the Parquet records with a marker.

```python
df["after_failure"] = df.serial_number.isin(failed)
failed.update(df.loc[df.failure.eq(1), "serial_number"].unique())
```

We update the set only after checking the current date. There were no later rows for a flagged serial in this quarter. All 945 flags represented distinct serials. The first flag means the first seen in the supplied period.

## 5. Convert capacities and infer brand labels

A missing or nonpositive capacity cannot identify a size group reliably. We keep such a value missing. The quarter had no invalid capacities. Every valid byte count stays in Parquet. Decimal TB uses a trillion bytes per unit.

```python
df["capacity_tb"] = (capacity / 10**12).round(2).astype("Float64")
labels = names.str.extract(r"^([A-Z]+)", expand=False).map(prefixes)
```

On October 1, drive `2206E608DB42` had 250,059,350,016 bytes. It belongs to the 0.25 TB group. Rounding to whole terabytes would show zero. We include every size, including smaller system drives.

The source provides model text. To infer brand, we check exact model codes before familiar prefixes such as ST and SEAGATE. The original prefix-only rule left 63,820 drive-days grouped under Unknown. These came from four distinct labels. We checked their meaning against vendor documents.

| Source label | Distinct IDs | Drive-days | Failures | Treatment |
| --- | ---: | ---: | ---: | --- |
| WUH721816ALE6L4 | 352 | 24,001 | 1 | [Western Digital Ultrastar](https://documents.westerndigital.com/content/dam/doc-library/en_us/assets/public/western-digital/product/data-center-drives/ultrastar-dc-hc500-series/data-sheet-ultrastar-dc-hc550.pdf#page=2), grouped under WDC |
| SSDSCKKB240GZR | 1 | 92 | 0 | [Intel S4520](https://www.dell.com/support/home/en-gb/drivers/driversdetails?driverid=9rf8x) |
| SSDSCKKB480G8R | 1 | 92 | 0 | [Intel S4510](https://www.dell.com/support/home/en-us/drivers/driversdetails?driverid=5wh9v) |
| DELLBOSS VD | 431 | 39,635 | 0 | [Dell BOSS virtual boot device](https://www.dell.com/support/kbdoc/en-ie/000177584/automating-operating-system-deployment-to-dell-boss-techniques-for-different-operating-systems), shown separately |

```python
prefix = names.str.extract(r"^([A-Z]+)", expand=False)
labels = names.map(MODEL_BRANDS).fillna(prefix.map(prefixes))
labels = labels.mask(names.eq("DELLBOSS VD"), "Dell BOSS (virtual)")
```

This assigns 24,185 observations to documented drive brands. We do not extrapolate from those three exact codes to every unfamiliar model with the same initial letters. WDC now has 96 failures over 7,588,977 drive-days. Its displayed rate still rounds to 1.26. Intel has 184 drive-days, so it appears in the count view and table only.

Dell identifies DELLBOSS VD as the BOSS device label. It does not establish the underlying SSD manufacturer. Its 431 identifiers refer to devices reported by the source. The number of physical SSDs behind them is unknown. We keep all these records in the fleet totals. The dashboard lists them below the physical brand comparison. Future unresolved labels also stay in totals and appear separately. This quarter has zero remaining unresolved labels and the same 945 failures overall.

## 6. Distinguish zero hours from unknown hours

```python
hours = pd.to_numeric(df.smart_9_raw, errors="coerce")
df["hours"] = hours.where(hours.between(0, 1_000_000)).astype("Float64")
df["temperature"] = temp.where(temp.between(-40, 100)).astype("Float64")
```

The broad ranges are screening choices for this project. SMART 194 remains a raw temperature-related reading because reporting can vary by model. The 39,741 missing hour readings and 40,293 missing SMART 194 readings match the original blanks. No additional values were excluded by the ranges here.

The source explicitly reported **761 zero-hour values**. Drive `ZA13M4GC` on October 1 is one example. We count these as measured. Of the 945 failures, 19 had missing hours. The histogram includes 926. Replacing missing hours with zero would add 19 failures to the first band incorrectly.

## 7. Keep missing, zero and positive SMART 197 readings separate

[Backblaze documents SMART 197](https://www.backblaze.com/docs/cloud-storage-hard-drive-smart-stats-and-failure-rates) as the pending sector counter. We require a nonnegative whole number. Unsupported or missing readings remain unknown. Model `TOSHIBA MG08ACA16TEY` alone accounts for 449,560 missing observations, so missingness varies with model.

```python
reading = pd.Series("Missing", index=data.index)
reading.loc[data.pending.eq(0)] = "Zero"
reading.loc[data.pending.gt(0)] = "Positive"
```

| Reading | Drive-days | First failures | Per 100,000 drive-days |
| --- | ---: | ---: | ---: |
| Zero | 29,585,022 | 364 | 1.23 |
| Positive | 570,882 | 505 | 88.46 |
| Missing | 785,804 | 76 | 9.67 |

If we called every blank zero, the zero group would include 440 failures over 30,370,826 drive-days. Its rate would rise from 1.23 to 1.45. These are readings on the observation date. A same-day association cannot establish advance warning or causation.

## 8. Reconcile Parquet and SQLite

The program checks that retained observations plus exclusions equal the input row count and that the daily serial key is unique. We write one Parquet file per input date. In `database.py` one scan selects eight dashboard columns through the first observed failure. A second scan selects only first failures and two columns for the histogram.

```python
return (pl.scan_parquet(folder / "cleaned" / "*.parquet")
        .filter((pl.col("failure") == 1) & ~pl.col("after_failure"))
        .select("serial_number", "hours")
        .collect().to_pandas())
```

The result is 945 records before removing missing hours. This smaller query does not determine the overall denominator. There were **30,941,708 original rows, 30,941,708 cleaned records and 30,941,708 SQLite observations** covering 341,664 distinct drives. The program verifies SQL row and event counts against the results before insertion.

## 9. Plot rates with the correct denominator

We sum daily event counts and observed drive-days before dividing.

```python
result = groups.groupby(key, as_index=False)[["drive_days", "failures"]].sum()
result["per_100k"] = result.failures / result.drive_days * 100_000
```

- **Bars** compare group size and event frequency. The 16 TB group had 222 failures over 10,643,154 drive-days. The 14 TB group had 143 over 5,441,318. The rates reverse the order at 2.09 versus 2.63.
- **Line chart** shows the daily pattern. October 23 had the highest count, 32. The calendar reindex preserves gaps instead of recording absent dates as zero.
- **Histogram** groups failures by recorded hours. The 40,000–49,999 band had 215 failures in 6,528,492 measured drive-days, or 3.29 per 100,000. The next band had 154 over 2,105,532, or 7.31 per 100,000.

The pooled rate is 945 / 30,941,708 × 100,000 = **3.05**. A minimum of 10,000 drive-days limits the displayed group rates. It is a presentation rule, not a significance test. The count view and totals keep all groups. Changes in model, age and workload can influence comparisons.
