"""Ingest: EMI final energy (spot) prices -> SQLite.

Downloads the most recent *final* (non-interim) daily price file and loads the
node-level prices. This is the free, no-API-key way to get a "current spot
price" — the EM6 live feed is currently auth-gated (see docs/data-sources.md).

Usage (from the repository root):

    python -m ingest.spot
    python -m ingest.spot --db /tmp/test.db
"""
from __future__ import annotations

import argparse
import csv
import sys
import urllib.error
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from ingest.common import download, get_connection, upsert_meta
from ingest.config import (
    DB_PATH,
    FINAL_PRICES_FILE_TEMPLATE,
    FINAL_PRICES_URL,
    RAW_DIR,
    REQUIRED_PRICE_COLUMNS,
    USER_AGENT,
)
from ingest.validation import missing_columns, validate_price_records


def latest_final_url(max_back_days: int = 10) -> str:
    """Return the URL of the newest *final* (non-interim) price file.

    EMI publishes `{date}_FinalEnergyPrices_I.csv` (interim) for the most recent
    day(s), then swaps it for `{date}_FinalEnergyPrices.csv` once prices are
    finalised. We walk backwards from today until we find a final file.
    """
    today = date.today()
    for offset in range(max_back_days + 1):
        d = today - timedelta(days=offset)
        url = f"{FINAL_PRICES_URL}/{FINAL_PRICES_FILE_TEMPLATE.format(date=d.strftime('%Y%m%d'))}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30):
                return url
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            raise
    raise RuntimeError(f"No final price file found in the last {max_back_days} days.")


def normalise(raw_rows: list[dict]) -> list[dict]:
    """The price CSV is already long format; we just rename/cast columns."""
    records: list[dict] = []
    for row in raw_rows:
        records.append(
            {
                "trading_date": row["TradingDate"],
                "trading_period": int(row["TradingPeriod"]),
                "poc_code": row["PointOfConnection"],
                "price_nzd_per_mwh": float(row["DollarsPerMegawattHour"]),
            }
        )
    return records


def load(conn, records: list[dict]) -> None:
    conn.executemany(
        """
        INSERT OR REPLACE INTO spot_price
            (trading_date, trading_period, poc_code, price_nzd_per_mwh)
        VALUES
            (:trading_date, :trading_period, :poc_code, :price_nzd_per_mwh)
        """,
        records,
    )
    conn.commit()


def run(db_path: Path = DB_PATH) -> int:
    url = latest_final_url()
    raw_path = RAW_DIR / url.rsplit("/", 1)[-1]

    print(f"Downloading {url}")
    download(url, raw_path)
    print(f"  -> {raw_path}")

    with raw_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        raw_rows = list(reader)

    missing = missing_columns(header, REQUIRED_PRICE_COLUMNS)
    if missing:
        print(f"ERROR: missing required columns: {missing}", file=sys.stderr)
        return 1

    records = normalise(raw_rows)
    report = validate_price_records(records)
    print(f"Validated {len(records):,} price records")
    print(report)

    if not report.ok:
        print("ERROR: validation failed - nothing was written to the database.", file=sys.stderr)
        return 1

    conn = get_connection(db_path)
    load(conn, records)
    upsert_meta(conn, "spot_price", len(records), url)
    conn.close()

    print(f"Loaded {len(records):,} rows into {db_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest EMI final energy prices.")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="SQLite path.")
    args = parser.parse_args(argv)
    return run(args.db)


if __name__ == "__main__":
    raise SystemExit(main())
