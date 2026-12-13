"""Combine counts first so that large and small days get the right weight."""
import pandas as pd

MIN_DAYS = 10_000


def counts(data, key):
    return data.groupby(key, observed=True).failure.agg(drive_days="size", failures="sum").reset_index()


def day_groups(data):
    hours = (data.hours // 10_000) * 10_000
    reading = pd.Series("Missing", index=data.index)
    reading.loc[data.pending.eq(0)] = "Zero"
    reading.loc[data.pending.gt(0)] = "Positive"
    return {"by_brand": counts(data, "brand"),
            "by_capacity": counts(data, "capacity_tb"),
            "by_hours": counts(data.assign(hour_band=hours), "hour_band"),
            "by_pending": counts(data.assign(reading=reading), "reading")}


def combine(frames):
    groups = pd.concat(frames, ignore_index=True)
    key = groups.columns[0]
    result = groups.groupby(key, as_index=False)[["drive_days", "failures"]].sum()
    result["per_100k"] = result.failures / result.drive_days * 100_000
    return result


def calendar(daily):
    daily = pd.DataFrame(daily).set_index("date")
    dates = pd.date_range(daily.index.min(), daily.index.max(), name="date")
    daily = daily.reindex(dates).reset_index()
    # Gaps in the source have no measured rate or count.
    daily.loc[daily.drive_days.eq(0), "failures"] = None
    daily.date = daily.date.dt.strftime("%Y-%m-%d")
    return daily
