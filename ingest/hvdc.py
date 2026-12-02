"""Ingest: EMI HVDC link flow CSV -> SQLite (long format).

The HVDC (high-voltage direct current) link carries power between Benmore in
the South Island and Haywards in the North Island. This is the physical
manifestation of the island surplus/deficit the region mapping exposes.

Usage (from the repository root):

    python -m ingest.hvdc                 # most recent completed month
    python -m ingest.hvdc --month 2026-10
"""
from __future__ import annotations

import argparse
import csv
import sys
import urllib.error
from datetime import date
from pathlib import Path

from ingest.common import download, get_connection, month_before, period_start, upsert_meta
from ingest.config import (
    DB_PATH,
    HVDC_URL_TEMPLATE,
    RAW_DIR,
    REQUIRED_HVDC_COLUMNS,
    TRADING_PERIOD_COLUMNS,
)
from ingest.validation import missing_columns, validate_demand_records


def build_url(year: int, month: int) -> str:
    return HVDC_URL_TEMPLATE.format(period=f"{year:04d}{month:02d}")


def normalise(raw_rows: list[dict]) -> list[dict]:
    """Pivot the wide CSV into long records, keeping flow direction."""
    records: list[dict] = []
    for row in raw_rows:
        td = row["Trading_Date"]
        for tp in range(1, len(TRADING_PERIOD_COLUMNS) + 1):
            raw = (row.get(f"TP{tp}") or "").strip()
            if raw == "":
                continue
            records.append(
                {
                    "trading_date": td,
                    "trading_period": tp,
                    "period_start": period_start(td, tp),
                    "poc_code": row.get("POC", ""),
                    "flow_direction": row.get("Flow_Direction", ""),
                    "kwh": float(raw),
                }
            )
    return records


def load(conn, records: list[dict]) -> None:
    conn.executemany(
        """
        INSERT OR REPLACE INTO hvdc_flows
            (trading_date, trading_period, period_start, poc_code, flow_direction, kwh)
        VALUES
            (:trading_date, :trading_period, :period_start, :poc_code, :flow_direction, :kwh)
        """,
        records,
    )
    conn.commit()


def run(year: int, month: int, db_path: Path = DB_PATH) -> int:
    # Same ~1 month publication lag as the other metered datasets.
    raw_path: Path | None = None
    url: str | None = None
    for _ in range(4):
        candidate_url = build_url(year, month)
        candidate_path = RAW_DIR / f"{year:04d}{month:02d}_HVDC_flows.csv"
        print(f"Downloading {candidate_url}")
        try:
            download(candidate_url, candidate_path)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                print("  -> not available yet (404); trying the previous month")
                year, month = month_before(date(year, month, 1))
                continue
            raise
        raw_path, url = candidate_path, candidate_url
        break
    else:
        print("ERROR: no HVDC file found in the last 4 months.", file=sys.stderr)
        return 1

    print(f"  -> {raw_path}")

    with raw_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        raw_rows = list(reader)

    missing = missing_columns(header, REQUIRED_HVDC_COLUMNS)
    if missing:
        print(f"ERROR: missing required columns: {missing}", file=sys.stderr)
        return 1

    records = normalise(raw_rows)
    # HVDC kWh is a magnitude (direction is in flow_direction), so the generic
    # kWh time-series validator applies unchanged.
    report = validate_demand_records(records)
    print(f"Validated {len(records):,} HVDC records for {year:04d}-{month:02d}")
    print(report)

    if not report.ok:
        print("ERROR: validation failed - nothing was written to the database.", file=sys.stderr)
        return 1

    conn = get_connection(db_path)
    conn.execute(
        "DELETE FROM hvdc_flows WHERE trading_date LIKE ?",
        (f"{year:04d}-{month:02d}-%",),
    )
    load(conn, records)
    upsert_meta(conn, "hvdc_flows", len(records), url)
    conn.close()

    print(f"Loaded {len(records):,} rows into {db_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest EMI HVDC link flow data.")
    parser.add_argument(
        "--month",
        help="Period as YYYY-MM (default: most recent completed month).",
    )
    parser.add_argument("--db", type=Path, default=DB_PATH, help="SQLite path.")
    args = parser.parse_args(argv)

    if args.month:
        try:
            year_s, month_s = args.month.split("-")
            year, month = int(year_s), int(month_s)
        except ValueError:
            parser.error("--month must be YYYY-MM")
        if not (1 <= month <= 12):
            parser.error("month must be 1..12")
    else:
        year, month = month_before(date.today())

    return run(year, month, args.db)


if __name__ == "__main__":
    raise SystemExit(main())
