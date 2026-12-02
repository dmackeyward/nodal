"""Streamlit status page for Nodal (v1 UI).

Run from the repository root:

    streamlit run dashboard/app.py

This is a thin view over the same SQLite database the FastAPI endpoint reads.
When a React frontend replaces Streamlit, it will call the API instead.
"""
from __future__ import annotations

import sys
from pathlib import Path

# Make `ingest`/`analysis` importable when Streamlit runs this file as a script.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from analysis.metrics import (  # noqa: E402
    available_dates,
    daily_demand,
    daily_generation_by_fuel,
    generation_demand_half_hourly,
    hvdc_net_flow_daily,
    hvdc_net_flow_half_hourly,
    price_spread,
    spot_price_for_day,
)
from ingest.common import get_connection  # noqa: E402
from ingest.config import REFERENCE_NODE  # noqa: E402

st.set_page_config(page_title="Nodal — NZ electricity grid", layout="wide")

st.title("⚡ Nodal")
st.caption("A personal, educational dashboard of New Zealand's electricity grid.")

conn = get_connection()

generation_meta = conn.execute(
    "SELECT * FROM ingest_meta WHERE dataset = 'generation'"
).fetchone()
spot_meta = conn.execute("SELECT * FROM ingest_meta WHERE dataset = 'spot_price'").fetchone()
demand_meta = conn.execute("SELECT * FROM ingest_meta WHERE dataset = 'demand'").fetchone()
generation_rows = conn.execute("SELECT COUNT(*) FROM generation").fetchone()[0]
spot_rows = conn.execute("SELECT COUNT(*) FROM spot_price").fetchone()[0]
demand_rows = conn.execute("SELECT COUNT(*) FROM demand").fetchone()[0]
demand_mwh = conn.execute(
    "SELECT ROUND(SUM(kwh) / 1000.0, 0) FROM demand"
).fetchone()[0] or 0

col1, col2, col3, col4 = st.columns(4)
with col1:
    st.metric("Generation rows", f"{generation_rows:,}")
    st.caption(f"Last refresh: {generation_meta['last_refresh_utc'] if generation_meta else 'never'}")
with col2:
    st.metric("Grid demand", f"{demand_mwh:,.0f} MWh", help=f"{demand_rows:,} demand records")
    st.caption(f"Last refresh: {demand_meta['last_refresh_utc'] if demand_meta else 'never'}")
with col3:
    latest = conn.execute(
        """
        SELECT trading_date, trading_period, price_nzd_per_mwh
        FROM spot_price
        WHERE poc_code = ?
        ORDER BY trading_date DESC, trading_period DESC
        LIMIT 1
        """,
        (REFERENCE_NODE,),
    ).fetchone()
    if latest:
        st.metric(
            f"Spot price ({REFERENCE_NODE})",
            f"${latest['price_nzd_per_mwh']:.2f}/MWh",
            help=f"Trading period {latest['trading_period']} on {latest['trading_date']}",
        )
    else:
        st.metric(f"Spot price ({REFERENCE_NODE})", "n/a")
with col4:
    st.metric("Spot-price rows", f"{spot_rows:,}")
    st.caption(f"Last refresh: {spot_meta['last_refresh_utc'] if spot_meta else 'never'}")

st.divider()

st.subheader("Generation by fuel (MWh, last loaded month)")
fuel_rows = conn.execute(
    """
    SELECT fuel_code, ROUND(SUM(kwh) / 1000.0, 0) AS mwh
    FROM generation
    GROUP BY fuel_code
    ORDER BY mwh DESC
    """
).fetchall()

if fuel_rows:
    st.bar_chart({row["fuel_code"]: [row["mwh"]] for row in fuel_rows})
else:
    st.info("No generation data yet — run `python -m ingest.generation` first.")

st.subheader("Generation vs demand by island (MWh)")
island_gen = {
    r["island"]: r["mwh"]
    for r in conn.execute(
        """
        SELECT COALESCE(m.island, 'Unknown') AS island, ROUND(SUM(g.kwh) / 1000.0, 0) AS mwh
        FROM generation g LEFT JOIN poc_mapping m ON g.poc_code = m.poc_code
        GROUP BY m.island
        """
    ).fetchall()
}
island_dem = {
    r["island"]: r["mwh"]
    for r in conn.execute(
        """
        SELECT COALESCE(m.island, 'Unknown') AS island, ROUND(SUM(d.kwh) / 1000.0, 0) AS mwh
        FROM demand d LEFT JOIN poc_mapping m ON d.poc_code = m.poc_code
        GROUP BY m.island
        """
    ).fetchall()
}
if island_gen or island_dem:
    islands = sorted(set(island_gen) | set(island_dem))
    table = "| Island | Generation (MWh) | Demand (MWh) |\n|---|---:|---:|\n"
    table += "\n".join(
        f"| {i} | {island_gen.get(i, 0):,.0f} | {island_dem.get(i, 0):,.0f} |"
        for i in islands
    )
    st.markdown(table)
else:
    st.info("No region mapping yet — run `python -m ingest.mapping` first.")

st.subheader("Time series")

gen_dates = available_dates(conn, "generation")
if gen_dates:
    day = st.selectbox("Day (generation & demand)", gen_dates, index=len(gen_dates) - 1)
    gd = generation_demand_half_hourly(conn, day)
    if not gd.empty:
        st.markdown("**Generation vs demand (half-hourly, MWh)**")
        st.line_chart(gd[["generation_mwh", "demand_mwh"]])
    hv = hvdc_net_flow_half_hourly(conn, day)
    if not hv.empty:
        st.markdown("**HVDC flow (south → north, MWh)**")
        st.line_chart(hv)
else:
    st.info("No generation data yet — run `python -m ingest.generation` first.")

fuel_daily = daily_generation_by_fuel(conn)
if not fuel_daily.empty:
    st.markdown("**Daily generation by fuel (MWh)**")
    st.area_chart(fuel_daily)

dem_daily = daily_demand(conn)
if not dem_daily.empty:
    st.markdown("**Daily demand (MWh)**")
    st.line_chart(dem_daily)

hvd = hvdc_net_flow_daily(conn)
if not hvd.empty:
    st.markdown("**Daily HVDC flow (south → north, MWh)**")
    st.line_chart(hvd)

spot_dates = available_dates(conn, "spot_price")
if spot_dates:
    spot_day = st.selectbox("Day (spot price)", spot_dates, index=len(spot_dates) - 1)
    sp = spot_price_for_day(conn, spot_day)
    if not sp.empty:
        st.markdown(f"**Spot price over the day ({REFERENCE_NODE}, $/MWh)**")
        st.line_chart(sp)

period_key, spread = price_spread(conn)
if period_key and not spread.empty:
    td, tp = period_key
    lo = spread["price_nzd_per_mwh"].min()
    med = spread["price_nzd_per_mwh"].median()
    hi = spread["price_nzd_per_mwh"].max()
    st.markdown(f"**Spot prices across nodes** ({td} TP{tp})")
    st.caption(f"{len(spread)} nodes — min ${lo:.2f} · median ${med:.2f} · max ${hi:.2f}")
    hist = pd.cut(spread["price_nzd_per_mwh"], bins=15).value_counts().sort_index()
    hist.index = hist.index.astype(str)
    st.bar_chart(hist)

conn.close()

st.caption(
    "Personal educational project. Not affiliated with Nodal Exchange or any energy company."
)
