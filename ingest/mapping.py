"""Ingest: EMI network supply points (NSP) table -> SQLite POC->region mapping.

Downloads the latest NSP snapshot and loads a one-row-per-POC mapping of
island, zone, and network reporting region. This lets the dashboard aggregate
generation and demand by island (North/South) and Transpower zone.

Usage (from the repository root):

    python -m ingest.mapping
    python -m ingest.mapping --db /tmp/test.db
"""
from __future__ import annotations

import argparse
import csv
import sys
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from ingest.common import download, get_connection, upsert_meta
from ingest.config import (
    DB_PATH,
    NSP_FILE_TEMPLATE,
    NSP_URL,
    RAW_DIR,
    REQUIRED_NSP_COLUMNS,
    USER_AGENT,
)
from ingest.validation import missing_columns, validate_poc_mapping

_ISLAND_COL = "Island"
_ZONE_COL = "Zone"
_REGION_COL = "Network reporting region"


def latest_nsp_url(max_back_days: int = 10) -> str:
    """Return the URL of the newest NSP snapshot, walking back from today."""
    today = date.today()
    for offset in range(max_back_days + 1):
        d = today - timedelta(days=offset)
        url = f"{NSP_URL}/{NSP_FILE_TEMPLATE.format(date=d.strftime('%Y%m%d'))}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=30):
                return url
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            raise
    raise RuntimeError(f"No NSP table found in the last {max_back_days} days.")


def _resolve(values: set[str]) -> str | None:
    """Pick a single deterministic value: prefer non-empty, then sorted-first."""
    non_empty = [v for v in values if v]
    return sorted(non_empty)[0] if non_empty else None


def normalise(raw_rows: list[dict]) -> list[dict]:
    """Collapse current NSP rows to one record per POC code.

    A single POC can have multiple NSPs (multiple network participants or
    generation types). Island is unambiguous; zone/region are resolved with a
    deterministic "prefer non-empty, then sorted-first" rule.
    """
    by_poc: dict[str, list[dict]] = defaultdict(list)
    for row in raw_rows:
        if row.get("Current flag") != "1":
            continue
        by_poc[row["POC code"]].append(row)

    records: list[dict] = []
    for poc, rows in by_poc.items():
        records.append(
            {
                "poc_code": poc,
                "island": _resolve({r[_ISLAND_COL] for r in rows}),
                "zone": _resolve({r[_ZONE_COL] for r in rows}),
                "region": _resolve({r[_REGION_COL] for r in rows}),
            }
        )
    return records


def load(conn, records: list[dict]) -> None:
    # Full snapshot: replace the whole mapping on each run.
    conn.execute("DELETE FROM poc_mapping")
    conn.executemany(
        """
        INSERT INTO poc_mapping (poc_code, island, zone, region)
        VALUES (:poc_code, :island, :zone, :region)
        """,
        records,
    )
    conn.commit()


def run(db_path: Path = DB_PATH) -> int:
    url = latest_nsp_url()
    raw_path = RAW_DIR / url.rsplit("/", 1)[-1]

    print(f"Downloading {url}")
    download(url, raw_path)
    print(f"  -> {raw_path}")

    with raw_path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames or []
        raw_rows = list(reader)

    missing = missing_columns(header, REQUIRED_NSP_COLUMNS)
    if missing:
        print(f"ERROR: missing required columns: {missing}", file=sys.stderr)
        return 1

    records = normalise(raw_rows)
    report = validate_poc_mapping(records)
    print(f"Validated {len(records):,} POC mappings")
    print(report)

    if not report.ok:
        print("ERROR: validation failed - nothing was written to the database.", file=sys.stderr)
        return 1

    conn = get_connection(db_path)
    load(conn, records)
    upsert_meta(conn, "mapping", len(records), url)
    conn.close()

    print(f"Loaded {len(records):,} POC mappings into {db_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest the EMI NSP table (POC -> region).")
    parser.add_argument("--db", type=Path, default=DB_PATH, help="SQLite path.")
    args = parser.parse_args(argv)
    return run(args.db)


if __name__ == "__main__":
    raise SystemExit(main())
