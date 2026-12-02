"""Shared database and download helpers for the ingest scripts."""
from __future__ import annotations

import sqlite3
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from ingest.config import DB_PATH, USER_AGENT


def month_before(d: date) -> tuple[int, int]:
    """The most recent completed calendar month, as (year, month)."""
    if d.month == 1:
        return d.year - 1, 12
    return d.year, d.month - 1


def period_start(trading_date: str, trading_period: int) -> str:
    """Naive NZ wall-clock start of a trading period.

    Trading period N starts at (N - 1) * 30 minutes past midnight. This is a
    naive wall-clock time that ignores the daylight-saving 46/50-period days —
    see docs/data-sources.md for the caveat.
    """
    base = datetime.fromisoformat(trading_date)
    return (base + timedelta(minutes=30 * (trading_period - 1))).isoformat(sep=" ")


SCHEMA = """
-- Normalised generation: one row per (plant, network, trading period), kWh per
-- period. `nwk_code` is part of the key because a single plant's output can be
-- apportioned across multiple network owners (e.g. MRPL + POCO) at one POC —
-- see docs/data-sources.md.
CREATE TABLE IF NOT EXISTS generation (
    id INTEGER PRIMARY KEY,
    trading_date TEXT NOT NULL,
    trading_period INTEGER NOT NULL,
    period_start TEXT NOT NULL,   -- naive NZ wall-clock start (see docs)
    site_code TEXT,
    poc_code TEXT,
    nwk_code TEXT,
    gen_code TEXT,
    fuel_code TEXT,
    tech_code TEXT,
    kwh REAL NOT NULL,
    UNIQUE (trading_date, trading_period, poc_code, nwk_code, gen_code, fuel_code)
);

-- Wholesale energy prices: one row per (node, trading period), $/MWh.
CREATE TABLE IF NOT EXISTS spot_price (
    id INTEGER PRIMARY KEY,
    trading_date TEXT NOT NULL,
    trading_period INTEGER NOT NULL,
    poc_code TEXT NOT NULL,
    price_nzd_per_mwh REAL NOT NULL,
    UNIQUE (trading_date, trading_period, poc_code)
);

-- Grid offtake (demand/load): one row per (point of connection, trading
-- period), kWh per period. `generation_type` (GD/GG/GN) and `trader` are
-- preserved as informative metadata.
CREATE TABLE IF NOT EXISTS demand (
    id INTEGER PRIMARY KEY,
    trading_date TEXT NOT NULL,
    trading_period INTEGER NOT NULL,
    period_start TEXT NOT NULL,   -- naive NZ wall-clock start (see docs)
    poc_code TEXT NOT NULL,
    nwk_code TEXT,
    generation_type TEXT,
    trader TEXT,
    kwh REAL NOT NULL,
    UNIQUE (trading_date, trading_period, poc_code, nwk_code)
);

-- Point-of-connection -> region mapping (from EMI's NSP table). One row per
-- POC; island is authoritative, zone/region may be NULL for a few edge cases.
CREATE TABLE IF NOT EXISTS poc_mapping (
    poc_code TEXT PRIMARY KEY,
    island TEXT,
    zone TEXT,
    region TEXT
);

-- HVDC link flow (Benmore <-> Haywards): one row per (end, direction, period).
-- flow_direction 'X' is export *from* the grid at that end, 'I' is import.
CREATE TABLE IF NOT EXISTS hvdc_flows (
    id INTEGER PRIMARY KEY,
    trading_date TEXT NOT NULL,
    trading_period INTEGER NOT NULL,
    period_start TEXT NOT NULL,
    poc_code TEXT NOT NULL,       -- BEN2201 (south) or HAY2201 (north)
    flow_direction TEXT NOT NULL, -- 'I' or 'X'
    kwh REAL NOT NULL,
    UNIQUE (trading_date, trading_period, poc_code, flow_direction)
);

-- Bookkeeping so the dashboard/API can show "last refresh" and "rows loaded".
CREATE TABLE IF NOT EXISTS ingest_meta (
    dataset TEXT PRIMARY KEY,
    last_refresh_utc TEXT,
    rows_loaded INTEGER,
    source_url TEXT,
    status TEXT
);
"""


def get_connection(db_path: Path | str = DB_PATH) -> sqlite3.Connection:
    """Open (creating if needed) the SQLite database with its schema applied."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def upsert_meta(
    conn: sqlite3.Connection,
    dataset: str,
    rows_loaded: int,
    source_url: str,
    status: str = "ok",
) -> None:
    """Record a successful (or failed) ingest run for a dataset."""
    conn.execute(
        """
        INSERT INTO ingest_meta (dataset, last_refresh_utc, rows_loaded, source_url, status)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(dataset) DO UPDATE SET
            last_refresh_utc = excluded.last_refresh_utc,
            rows_loaded      = excluded.rows_loaded,
            source_url       = excluded.source_url,
            status           = excluded.status
        """,
        (
            dataset,
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
            rows_loaded,
            source_url,
            status,
        ),
    )
    conn.commit()


def download(url: str, dest: Path) -> Path:
    """Download a public CSV to disk, streaming rather than loading it in RAM."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    dest.write_bytes(data)
    return dest
