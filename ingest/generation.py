"""Ingest: EMI generation-by-plant CSV -> SQLite (long format).

Downloads a monthly wide CSV (one row per plant per day, TP1..TP50 columns),
normalises it to one row per (plant, trading period), validates it, and loads
it into SQLite.

Usage (from the repository root):

    python -m ingest.generation                 # most recent completed month
    python -m ingest.generation --month 2025-12
    python -m ingest.generation --month 2025-12 --db /tmp/test.db
"""
from __future__ import annotations

import argparse
import csv
import sys
import urllib.error
from datetime import date, datetime, timedelta
from pathlib import Path

from ingest.common import download, get_connection, upsert_meta
from ingest.config import (
    DB_PATH,
    GENERATION_URL_TEMPLATE,
    RAW_DIR,
    REQUIRED_GENERATION_COLUMNS,
    TRADING_PERIOD_COLUMNS,
)
from ingest.validation import (
    missing_columns,
    normalise_fuel_code,
    validate_generation_records,
)


def month_before(d: date) -> tuple[int, int]:
    """The most recent completed calendar month, as (year, month)."""
    if d.month == 1:
        return d.year - 1, 12
    return d.year, d.month - 1


def build_url(year: int, month: int) -> str:
    return GENERATION_URL_TEMPLATE.format(period=f"{year:04d}{month:02d}")


def period_start(trading_date: str, trading_period: int) -> str:
    """Naive NZ wall-clock start of a trading period.

    Trading period N starts at (N - 1) * 30 minutes past midnight. This is a
    naive wall-clock time that ignores the daylight-saving 46/50-period days —
    see docs/data-sources.md for the caveat.
    """
    base = datetime.fromisoformat(trading_date)
    return (base + timedelta(minutes=30 * (trading_period - 1))).isoformat(sep=" ")


def normalise(raw_rows: list[dict]) -> list[dict]:
    """Pivot the wide CSV into long records, skipping empty trading periods.

    EMI's monthly file has columns TP1..TP50 where only TP1..TP48 are populated
    on a normal day; empty cells (e.g. TP49/TP50) are dropped rather than loaded
    as zeros.
    """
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
                    "site_code": row.get("Site_Code", ""),
                    "poc_code": row.get("POC_Code", ""),
                    "nwk_code": row.get("Nwk_Code", ""),
                    "gen_code": row.get("Gen_Code", ""),
                    "fuel_code": normalise_fuel_code(row.get("Fuel_Code", "")),
                    "tech_code": row.get("Tech_Code", ""),
                    "kwh": float(raw),
                }
            )
    return records


def load(conn, records: list[dict]) -> None:
    conn.executemany(
        """
        INSERT OR REPLACE INTO generation
            (trading_date, trading_period, period_start, site_code, poc_code,
             nwk_code, gen_code, fuel_code, tech_code, kwh)
        VALUES
            (:trading_date, :trading_period, :period_start, :site_code, :poc_code,
             :nwk_code, :gen_code, :fuel_code, :tech_code, :kwh)
        """,
        records,
    )
    conn.commit()


def run(year: int, month: int, db_path: Path = DB_PATH) -> int:
    # EMI publishes the monthly generation file with roughly one month of lag
    # (e.g. November's file appears in mid-December). Walk back a few months so
    # a default run always lands on an available file instead of 404-ing.
    raw_path: Path | None = None
    url: str | None = None
    for _ in range(4):
        candidate_url = build_url(year, month)
        candidate_path = RAW_DIR / f"{year:04d}{month:02d}_Generation_MD.csv"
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
        print("ERROR: no generation file found in the last 4 months.", file=sys.stderr)
        return 1

    print(f"  -> {raw_path}")

    with raw_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        raw_rows = list(reader)

    missing = missing_columns(header, REQUIRED_GENERATION_COLUMNS)
    if missing:
        print(f"ERROR: missing required columns: {missing}", file=sys.stderr)
        return 1

    records = normalise(raw_rows)
    report = validate_generation_records(records)
    print(f"Validated {len(records):,} records for {year:04d}-{month:02d}")
    print(report)

    if not report.ok:
        print("ERROR: validation failed - nothing was written to the database.", file=sys.stderr)
        return 1

    conn = get_connection(db_path)
    # Delete this month's rows first so re-runs are idempotent even when the
    # fuel-code normalisation changes (which would otherwise leave stale rows
    # under the old canonical value's unique key).
    conn.execute(
        "DELETE FROM generation WHERE trading_date LIKE ?",
        (f"{year:04d}-{month:02d}-%",),
    )
    load(conn, records)
    upsert_meta(conn, "generation", len(records), url)
    conn.close()

    print(f"Loaded {len(records):,} rows into {db_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest EMI generation-by-plant data.")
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
