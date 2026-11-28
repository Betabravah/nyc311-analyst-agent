"""Download NYC 311 service requests from NYC Open Data into monthly Parquet files.

Source: "311 Service Requests" (dataset id erm2-nwe9) on data.cityofnewyork.us,
served through the Socrata SODA API. No API key is needed for this volume.

The script is resumable: a month that already has a Parquet file is skipped, and
pages of a partly downloaded month are kept in data/raw/_pages/ until the month
is complete.

Usage:
    python ingest/download_311.py                       # default window
    python ingest/download_311.py --start 2026-05 --end 2026-10
    python ingest/download_311.py --only 2026-07        # a single month
"""
from __future__ import annotations

import argparse
import gzip
import sys
import time
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

import duckdb

DATASET_URL = "https://data.cityofnewyork.us/resource/erm2-nwe9.csv"
COLUMNS = [
    "unique_key", "created_date", "closed_date", "agency", "agency_name",
    "complaint_type", "descriptor", "location_type", "incident_zip", "status",
    "community_board", "borough", "open_data_channel_type", "latitude", "longitude",
]
PAGE_SIZE = 50_000
# The eval suite's gold answers are computed from whatever is in the warehouse,
# so the window can change. This default keeps the download to about 2M rows.
DEFAULT_START, DEFAULT_END = "2026-05", "2026-10"

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PAGE_DIR = RAW_DIR / "_pages"


def month_range(start: str, end: str) -> list[date]:
    y, m = map(int, start.split("-"))
    end_y, end_m = map(int, end.split("-"))
    months = []
    while (y, m) <= (end_y, end_m):
        months.append(date(y, m, 1))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return months


def next_month(d: date) -> date:
    return date(d.year + 1, 1, 1) if d.month == 12 else date(d.year, d.month + 1, 1)


def fetch_page(month: date, offset: int, dest: Path, retries: int = 4) -> int:
    """Fetch one page of a month to dest. Returns the number of data rows."""
    params = {
        "$select": ",".join(COLUMNS),
        "$where": f"created_date >= '{month.isoformat()}' AND created_date < '{next_month(month).isoformat()}'",
        "$order": "unique_key",
        "$limit": PAGE_SIZE,
        "$offset": offset,
    }
    url = DATASET_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                body = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            break
        except Exception as exc:  # network errors are retried with backoff
            if attempt == retries - 1:
                raise
            wait = 5 * (attempt + 1)
            print(f"    retrying in {wait}s after: {exc}", flush=True)
            time.sleep(wait)
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(body)
    tmp.replace(dest)
    return max(body.count(b"\n") - 1, 0)


def download_month(month: date) -> Path:
    label = month.strftime("%Y-%m")
    out = RAW_DIR / f"service_requests_{label}.parquet"
    if out.exists():
        print(f"{label}: already downloaded, skipping")
        return out

    PAGE_DIR.mkdir(parents=True, exist_ok=True)
    offset = 0
    while True:
        page = PAGE_DIR / f"{label}_{offset:08d}.csv"
        if page.exists():
            rows = max(page.read_bytes().count(b"\n") - 1, 0)
        else:
            started = time.time()
            rows = fetch_page(month, offset, page)
            print(f"{label}: rows {offset:>7,}-{offset + rows:>7,}  ({time.time() - started:.0f}s)", flush=True)
        if rows < PAGE_SIZE:
            break
        offset += PAGE_SIZE

    pages = str(PAGE_DIR / f"{label}_*.csv")
    con = duckdb.connect()
    # Everything is read as text; typing and cleaning happen in dbt staging.
    con.execute(
        f"COPY (SELECT * FROM read_csv('{pages}', header=true, all_varchar=true) ORDER BY unique_key) "
        f"TO '{out}' (FORMAT parquet, COMPRESSION zstd)"
    )
    total = con.execute(f"SELECT count(*) FROM '{out}'").fetchone()[0]
    con.close()
    for page in PAGE_DIR.glob(f"{label}_*.csv"):
        page.unlink()
    print(f"{label}: wrote {total:,} rows to {out.relative_to(ROOT)}")
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--start", default=DEFAULT_START, help="first month, YYYY-MM")
    parser.add_argument("--end", default=DEFAULT_END, help="last month, YYYY-MM")
    parser.add_argument("--only", help="download a single month, YYYY-MM")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    months = month_range(args.only, args.only) if args.only else month_range(args.start, args.end)
    for month in months:
        download_month(month)
    return 0


if __name__ == "__main__":
    sys.exit(main())
