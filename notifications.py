"""Send a single aggregate summary only when explicitly requested."""
import os
import re

import requests


def notify(totals):
    topic = os.getenv("NTFY_TOPIC", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", topic):
        raise ValueError("Set NTFY_TOPIC to a valid ntfy topic first.")
    message = (f"Backblaze, {totals['start']} to {totals['end']}\n"
               f"{totals['drives']:,.0f} drives, {totals['failures']:,.0f} failures.\n"
               f"{totals['per_100k']:,.2f} failures per 100,000 drive-days.\n"
               f"{totals['raw_rows']-totals['drive_days']:,.0f} rows outside the comparison.")
    response = requests.post("https://ntfy.sh/" + topic, data=message.encode(),
                             headers={"Title": "Disk analysis complete"}, timeout=10)
    response.raise_for_status()
