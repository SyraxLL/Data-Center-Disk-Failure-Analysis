from zipfile import BadZipFile

from flask import Flask, render_template, request

from analysis import MIN_DAYS
from charts import comparison, daily_chart, hour_chart
from cli import run
from database import DB, read_table

app = Flask(__name__)


@app.get("/")
def dashboard():
    metric = "failures" if request.args.get("view") == "count" else "per_100k"
    brands = read_table("by_brand").sort_values([metric, "drive_days"], ascending=[False, False])
    sizes = read_table("by_capacity")
    hours = read_table("by_hours")
    charts = [
        comparison(brands, "brand", metric),
        comparison(sizes, "capacity_tb", metric),
        daily_chart(read_table("daily")),
        hour_chart(read_table("failed_hours").hours),
    ]
    return render_template("dashboard.html", totals=read_table("totals").iloc[0],
                           metric=metric, charts=charts, brands=brands, sizes=sizes,
                           hours=hours, pending=read_table("by_pending"), threshold=MIN_DAYS)


@app.get("/pipeline")
def pipeline():
    return render_template("pipeline.html", totals=read_table("totals").iloc[0],
                           before=read_table("before"), after=read_table("after"),
                           steps=read_table("steps"), fields=read_table("fields"),
                           files=read_table("files"))


if __name__ == "__main__":
    if not DB.exists():
        try:
            run()
        except (ValueError, OSError, BadZipFile) as error:
            raise SystemExit(str(error)) from None
    app.run(host="127.0.0.1", port=5000)
