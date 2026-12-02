"""Chart-ready aggregations over the Nodal SQLite database.

Each function takes a `sqlite3.Connection` and returns a `pandas.DataFrame`
indexed by time (datetime or trading period), ready for Streamlit's built-in
chart widgets. They are pure query functions (no I/O besides the connection),
so they can be unit-tested against a small fixture database.
"""
from __future__ import annotations

import sqlite3

import pandas as pd

from ingest.config import HVDC_SOUTH, REFERENCE_NODE


def _read_sql(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> pd.DataFrame:
    return pd.read_sql_query(sql, conn, params=params)


def generation_demand_half_hourly(
    conn: sqlite3.Connection, trading_date: str
) -> pd.DataFrame:
    """Half-hourly total generation and demand (MWh) for a single date.

    Returns a DataFrame indexed by NZ wall-clock `period_start` with columns
    `generation_mwh` and `demand_mwh`.
    """
    gen = _read_sql(
        conn,
        """
        SELECT period_start, SUM(kwh) / 1000.0 AS generation_mwh
        FROM generation
        WHERE trading_date = ?
        GROUP BY period_start
        """,
        (trading_date,),
    )
    dem = _read_sql(
        conn,
        """
        SELECT period_start, SUM(kwh) / 1000.0 AS demand_mwh
        FROM demand
        WHERE trading_date = ?
        GROUP BY period_start
        """,
        (trading_date,),
    )
    df = pd.merge(gen, dem, on="period_start", how="outer").sort_values("period_start")
    df["period_start"] = pd.to_datetime(df["period_start"])
    return df.set_index("period_start").fillna(0.0)


def daily_generation_by_fuel(conn: sqlite3.Connection) -> pd.DataFrame:
    """Daily generation (MWh) by fuel type, indexed by date."""
    df = _read_sql(
        conn,
        """
        SELECT trading_date, fuel_code, SUM(kwh) / 1000.0 AS mwh
        FROM generation
        GROUP BY trading_date, fuel_code
        """,
    )
    piv = df.pivot_table(
        index="trading_date", columns="fuel_code", values="mwh", aggfunc="sum"
    ).fillna(0.0)
    piv.index = pd.to_datetime(piv.index)
    return piv


def daily_demand(conn: sqlite3.Connection) -> pd.DataFrame:
    """Daily total demand (MWh), indexed by date."""
    df = _read_sql(
        conn,
        """
        SELECT trading_date, SUM(kwh) / 1000.0 AS demand_mwh
        FROM demand
        GROUP BY trading_date
        ORDER BY trading_date
        """,
    )
    df["trading_date"] = pd.to_datetime(df["trading_date"])
    return df.set_index("trading_date")


def spot_price_for_day(
    conn: sqlite3.Connection, trading_date: str, node: str = REFERENCE_NODE
) -> pd.DataFrame:
    """Spot price ($/MWh) by trading period for a single date and node."""
    df = _read_sql(
        conn,
        """
        SELECT trading_period, price_nzd_per_mwh
        FROM spot_price
        WHERE poc_code = ? AND trading_date = ?
        ORDER BY trading_period
        """,
        (node, trading_date),
    )
    return df.set_index("trading_period")


def price_spread(
    conn: sqlite3.Connection,
    trading_date: str | None = None,
    trading_period: int | None = None,
) -> tuple[tuple[str, int] | None, pd.DataFrame]:
    """Prices across all nodes for the latest (or a given) trading period.

    Returns `((trading_date, trading_period), dataframe)` where the dataframe is
    sorted by price. This is the "one market, many prices" view that gives the
    project its name.
    """
    if trading_date is None or trading_period is None:
        row = conn.execute(
            """
            SELECT trading_date, trading_period
            FROM spot_price
            ORDER BY trading_date DESC, trading_period DESC
            LIMIT 1
            """
        ).fetchone()
        if row is None:
            return None, pd.DataFrame(columns=["poc_code", "price_nzd_per_mwh"])
        trading_date, trading_period = row["trading_date"], row["trading_period"]

    df = _read_sql(
        conn,
        """
        SELECT poc_code, price_nzd_per_mwh
        FROM spot_price
        WHERE trading_date = ? AND trading_period = ?
        ORDER BY price_nzd_per_mwh
        """,
        (trading_date, trading_period),
    )
    return (trading_date, trading_period), df


def hvdc_net_flow_half_hourly(
    conn: sqlite3.Connection, trading_date: str
) -> pd.DataFrame:
    """Net HVDC flow (MWh) for a single date; positive = south -> north."""
    df = _read_sql(
        conn,
        f"""
        SELECT period_start,
               SUM(CASE
                     WHEN poc_code = '{HVDC_SOUTH}' AND flow_direction = 'X' THEN kwh
                     WHEN poc_code = '{HVDC_SOUTH}' AND flow_direction = 'I' THEN -kwh
                     ELSE 0
                   END) / 1000.0 AS hvdc_mwh
        FROM hvdc_flows
        WHERE trading_date = ?
        GROUP BY period_start
        ORDER BY period_start
        """,
        (trading_date,),
    )
    df["period_start"] = pd.to_datetime(df["period_start"])
    return df.set_index("period_start")


def hvdc_net_flow_daily(conn: sqlite3.Connection) -> pd.DataFrame:
    """Daily net HVDC flow (MWh); positive = south -> north."""
    df = _read_sql(
        conn,
        f"""
        SELECT trading_date,
               SUM(CASE
                     WHEN poc_code = '{HVDC_SOUTH}' AND flow_direction = 'X' THEN kwh
                     WHEN poc_code = '{HVDC_SOUTH}' AND flow_direction = 'I' THEN -kwh
                     ELSE 0
                   END) / 1000.0 AS hvdc_mwh
        FROM hvdc_flows
        GROUP BY trading_date
        ORDER BY trading_date
        """,
    )
    df["trading_date"] = pd.to_datetime(df["trading_date"])
    return df.set_index("trading_date")


def available_dates(conn: sqlite3.Connection, table: str = "generation") -> list[str]:
    """Sorted list of distinct dates in a table (for a day picker)."""
    rows = _read_sql(
        conn, f"SELECT DISTINCT trading_date FROM {table} ORDER BY trading_date"
    )
    return rows["trading_date"].astype(str).tolist()
