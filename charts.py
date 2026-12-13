"""Small Matplotlib charts for the two ways of comparing failures."""
from base64 import b64encode
from io import BytesIO

import numpy as np
import pandas as pd
from matplotlib import dates as mdates
from matplotlib.ticker import MaxNLocator
from matplotlib.figure import Figure

from analysis import MIN_DAYS

BLUE = "#275aa7"
TEAL = "#167669"


def canvas(height=2.85):
    figure = Figure(figsize=(5.3, height), layout="constrained")
    ax = figure.subplots()
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, labelsize=10, colors="#35465a", pad=6)
    ax.set_axisbelow(True)
    return ax


def encode(ax):
    buffer = BytesIO()
    ax.figure.savefig(buffer, format="png", dpi=145)
    return b64encode(buffer.getvalue()).decode("ascii")


def comparison(table, category, metric):
    if metric == "per_100k" and category != "brand":
        table = table[table.drive_days >= MIN_DAYS]
    ax = canvas(max(3, len(table) * .27 + .45))
    if table.empty:
        message = "No groups meet the threshold" if metric == "per_100k" else "No identified groups"
        ax.text(.5, .5, message, ha="center")
        return encode(ax)
    if category == "brand":
        table = table.sort_values([metric, "drive_days"], ascending=[True, True])
        labels = table.brand
    else:
        table = table.sort_values("capacity_tb", ascending=False)
        labels = table.capacity_tb.map("{:g} TB".format)
    bars = ax.barh(labels, table[metric], height=.59, color=BLUE)
    ax.bar_label(bars, fmt="%.2f" if metric == "per_100k" else "%.0f", padding=5, color="#182941")
    ax.set_xlim(0, max(1, table[metric].max() * 1.22))
    ax.grid(axis="x", color="#e6ebf2")
    return encode(ax)


def daily_chart(daily):
    ax = canvas()
    days = pd.to_datetime(daily.date)
    ax.plot(days, daily.failures, color=TEAL, marker="o", markersize=3, linewidth=1.8)
    if len(days) == 1:
        ax.set_xticks(days)
    else:
        ax.set_xlim(days.min(), days.max())
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=3, maxticks=6))
    fmt = "%b %y" if len(days) > 150 else "%d %b"
    ax.xaxis.set_major_formatter(mdates.DateFormatter(fmt))
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", color="#e6ebf2")
    return encode(ax)


def hour_chart(hours):
    ax = canvas()
    last = max(80, int(hours.max() // 10000 + 1) * 10) if len(hours) else 80
    bins = np.arange(0, last + 10, 10)
    ax.hist(hours / 1000, bins=bins, color=TEAL, edgecolor="white")
    ax.set_xticks(bins[::max(1, len(bins) // 8)])
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.grid(axis="y", color="#e6ebf2")
    return encode(ax)
