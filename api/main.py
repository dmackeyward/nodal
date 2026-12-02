"""Minimal FastAPI app exposing the data pipeline's status.

Run from the repository root:

    python -m uvicorn api.main:app --reload

Then visit http://127.0.0.1:8000/status for JSON.

The JSON returned here is the *stable contract* a future React frontend would
consume, which keeps the Streamlit dashboard (and any later frontend) a thin,
replaceable view on top of the pipeline.
"""
from __future__ import annotations

import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

# Make `ingest` importable whether this is run via `uvicorn api.main:app` or
# `python -m uvicorn api.main:app` from the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import FastAPI  # noqa: E402

from ingest.common import get_connection  # noqa: E402
from ingest.config import REFERENCE_NODE  # noqa: E402

app = FastAPI(title="Nodal API", version="0.1.0")


def _meta(conn: sqlite3.Connection, dataset: str) -> dict:
    row = conn.execute(
        "SELECT * FROM ingest_meta WHERE dataset = ?", (dataset,)
    ).fetchone()
    if row is None:
        return {"dataset": dataset, "status": "never_run"}
    return dict(row)


def _latest_spot_price(conn: sqlite3.Connection) -> dict | None:
    row = conn.execute(
        """
        SELECT trading_date, trading_period, price_nzd_per_mwh
        FROM spot_price
        WHERE poc_code = ?
        ORDER BY trading_date DESC, trading_period DESC
        LIMIT 1
        """,
        (REFERENCE_NODE,),
    ).fetchone()
    if row is None:
        return None
    return {
        "node": REFERENCE_NODE,
        "trading_date": row["trading_date"],
        "trading_period": row["trading_period"],
        "price_nzd_per_mwh": row["price_nzd_per_mwh"],
    }


def _region_totals(conn: sqlite3.Connection, table: str) -> dict:
    """Sum a kWh table by island and by zone via the POC->region mapping."""
    island = {
        r["island"]: r["mwh"]
        for r in conn.execute(
            f"""
            SELECT COALESCE(m.island, 'Unknown') AS island,
                   ROUND(SUM(t.kwh) / 1000.0, 1) AS mwh
            FROM {table} t
            LEFT JOIN poc_mapping m ON t.poc_code = m.poc_code
            GROUP BY m.island
            ORDER BY mwh DESC
            """
        )
    }
    zone = {
        r["zone"]: r["mwh"]
        for r in conn.execute(
            f"""
            SELECT COALESCE(m.zone, 'Unknown') AS zone,
                   ROUND(SUM(t.kwh) / 1000.0, 1) AS mwh
            FROM {table} t
            LEFT JOIN poc_mapping m ON t.poc_code = m.poc_code
            GROUP BY m.zone
            ORDER BY mwh DESC
            """
        )
    }
    return {"by_island_mwh": island, "by_zone_mwh": zone}


@app.get("/")
def root() -> dict:
    return {
        "name": "Nodal",
        "description": "Personal educational dashboard of NZ's electricity grid.",
        "endpoints": ["/status"],
    }


@app.get("/status")
def status() -> dict:
    conn = get_connection()
    try:
        generation_meta = _meta(conn, "generation")
        spot_meta = _meta(conn, "spot_price")
        demand_meta = _meta(conn, "demand")

        total_rows = conn.execute("SELECT COUNT(*) FROM generation").fetchone()[0]
        fuel_totals = {
            r["fuel_code"]: r["mwh"]
            for r in conn.execute(
                """
                SELECT fuel_code, ROUND(SUM(kwh) / 1000.0, 1) AS mwh
                FROM generation
                GROUP BY fuel_code
                ORDER BY mwh DESC
                """
            )
        }

        demand_rows = conn.execute("SELECT COUNT(*) FROM demand").fetchone()[0]
        demand_mwh = conn.execute(
            "SELECT ROUND(SUM(kwh) / 1000.0, 1) FROM demand"
        ).fetchone()[0]

        return {
            "server_time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "generation": {
                **generation_meta,
                "total_rows_in_db": total_rows,
                "fuel_totals_mwh": fuel_totals,
                **_region_totals(conn, "generation"),
            },
            "demand": {
                **demand_meta,
                "total_rows_in_db": demand_rows,
                "total_mwh": demand_mwh,
                **_region_totals(conn, "demand"),
            },
            "spot_price": {
                **spot_meta,
                "latest": _latest_spot_price(conn),
            },
        }
    finally:
        conn.close()
