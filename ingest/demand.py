"""Ingest: EMI grid offtake (demand/load) CSV -> SQLite (long format).

Downloads a monthly wide CSV (one row per point of connection per day,
TP1..TP50 columns), normalises it to one row per (point, trading period),
validates it, and loads it into SQLite. This is the "how much electricity is
being consumed" counterpart to generation.

Note: demand comes from EMI's `Grid_export` dataset (Flow_Direction 'X').
Despite the name, that is electricity *leaving the grid to consumers*;
`Grid_import` is generation injected *into* the grid — see docs/data-sources.md.

Usage (from the repository root):

    python -m ingest.demand                 # most recent completed month
    python -m ingest.demand --month 2026-10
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
    DEMAND_URL_TEMPLATE,
    RAW_DIR,
    REQUIRED_DEMAND_COLUMNS,
    TRADING_PERIOD_COLUMNS,
)
from ingest.validation import missing_columns, validate_demand_records


def build_url(year: int, month: int) -> str:
    return DEMAND_URL_TEMPLATE.format(period=f"{year:04d}{month:02d}")


def normalise(raw_rows: list[dict]) -> list[dict]:
    """Pivot the wide CSV into long records, skipping empty trading periods."""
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
                    "nwk_code": row.get("Nwk_Code", ""),
                    "generation_type": row.get("Generation_Type", ""),
                    "trader": row.get("Trader", ""),
                    "kwh": float(raw),
                }
            )
    return records


def load(conn, records: list[dict]) -> None:
    conn.executemany(
        """
        INSERT OR REPLACE INTO demand
            (trading_date, trading_period, period_start, poc_code, nwk_code,
             generation_type, trader, kwh)
        VALUES
            (:trading_date, :trading_period, :period_start, :poc_code, :nwk_code,
             :generation_type, :trader, :kwh)
        """,
        records,
    )
    conn.commit()


def run(year: int, month: int, db_path: Path = DB_PATH) -> int:
    # Like the generation file, EMI publishes grid-export data with ~1 month of
    # lag. Walk back a few months so a default run lands on an available file.
    raw_path: Path | None = None
    url: str | None = None
    for _ in range(4):
        candidate_url = build_url(year, month)
        candidate_path = RAW_DIR / f"{year:04d}{month:02d}_Grid_export.csv"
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
        print("ERROR: no grid-export file found in the last 4 months.", file=sys.stderr)
        return 1

    print(f"  -> {raw_path}")

    with raw_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        raw_rows = list(reader)

    missing = missing_columns(header, REQUIRED_DEMAND_COLUMNS)
    if missing:
        print(f"ERROR: missing required columns: {missing}", file=sys.stderr)
        return 1

    records = normalise(raw_rows)
    report = validate_demand_records(records)
    print(f"Validated {len(records):,} demand records for {year:04d}-{month:02d}")
    print(report)

    if not report.ok:
        print("ERROR: validation failed - nothing was written to the database.", file=sys.stderr)
        return 1

    conn = get_connection(db_path)
    conn.execute(
        "DELETE FROM demand WHERE trading_date LIKE ?",
        (f"{year:04d}-{month:02d}-%",),
    )
    load(conn, records)
    upsert_meta(conn, "demand", len(records), url)
    conn.close()

    print(f"Loaded {len(records):,} rows into {db_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest EMI grid export (demand) data.")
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
