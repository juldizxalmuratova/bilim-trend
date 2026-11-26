"""SYNTHETIC TEST FIXTURES ONLY (never used for findings): writes raw run folders in the collector's format."""
import csv
import json
from datetime import date, timedelta
from pathlib import Path

OBS_COLUMNS = ["run_id", "obs_date", "observed_utc", "work_key", "subject", "list_name", "status", "reason",
               "want_to_read_count", "currently_reading_count", "already_read_count", "edition_count",
               "first_publish_year", "source_url", "raw_file"]


def write_run(raw, day, run_id, trigger, counts, subject="science", edition=5, year=2001, observed="03:20:00",
              status=None):
    """counts: {work_key: int or None}; None -> status 'missing' with a blank count."""
    d = Path(raw) / day.isoformat() / run_id
    d.mkdir(parents=True)
    rows = []
    for k, v in counts.items():
        st = (status or {}).get(k, "missing" if v is None else "valid")
        rows.append({c: "" for c in OBS_COLUMNS} | {
            "run_id": run_id, "obs_date": day.isoformat(), "observed_utc": f"{day.isoformat()}T{observed}.000+00:00",
            "work_key": k, "subject": subject, "list_name": "TREND", "status": st,
            "want_to_read_count": "" if v is None else v, "edition_count": edition, "first_publish_year": year})
    with open(d / "observations.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=OBS_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    (d / "run_summary.json").write_text(json.dumps({"run_id": run_id, "obs_date": day.isoformat(),
                                                    "trigger": trigger, "ok": True}))


def write_series(raw, start, series):
    """series: {work_key: [count_day0, count_day1, ...]} one scheduled run per consecutive day (None = missing)."""
    n = max(len(v) for v in series.values())
    for i in range(n):
        day = start + timedelta(days=i)
        write_run(raw, day, f"{day:%Y%m%d}T032000Z", "scheduled",
                  {k: v[i] for k, v in series.items() if i < len(v)})


D0 = date(2026, 11, 16)
