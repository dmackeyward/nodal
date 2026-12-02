"""Tests for analysis/metrics.py against a small fixture database."""
from __future__ import annotations

import pytest

from analysis.metrics import (
    available_dates,
    daily_demand,
    daily_generation_by_fuel,
    generation_demand_half_hourly,
    hvdc_net_flow_daily,
    hvdc_net_flow_half_hourly,
    price_spread,
    spot_price_for_day,
)
from ingest.common import get_connection


@pytest.fixture
def conn(tmp_path):
    c = get_connection(tmp_path / "test.db")

    c.executemany(
        """
        INSERT INTO generation
            (trading_date, trading_period, period_start, site_code, poc_code,
             nwk_code, gen_code, fuel_code, tech_code, kwh)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            ("2026-10-01", 1, "2026-10-01 00:00:00", "A", "A2201", "N", "g1", "Hydro", "Hydro", 1000.0),
            ("2026-10-01", 2, "2026-10-01 00:30:00", "A", "A2201", "N", "g1", "Hydro", "Hydro", 2000.0),
            ("2026-10-01", 1, "2026-10-01 00:00:00", "B", "B2201", "N", "g2", "Wind", "Wind", 500.0),
            ("2026-10-01", 2, "2026-10-01 00:30:00", "B", "B2201", "N", "g2", "Wind", "Wind", 500.0),
        ],
    )
    c.executemany(
        """
        INSERT INTO demand (trading_date, trading_period, period_start, poc_code, nwk_code, kwh)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            ("2026-10-01", 1, "2026-10-01 00:00:00", "C1101", "N", 3000.0),
            ("2026-10-01", 2, "2026-10-01 00:30:00", "C1101", "N", 4000.0),
        ],
    )
    c.executemany(
        """
        INSERT INTO spot_price (trading_date, trading_period, poc_code, price_nzd_per_mwh)
        VALUES (?, ?, ?, ?)
        """,
        [
            ("2026-10-01", 1, "BEN2201", 25.0),
            ("2026-10-01", 2, "BEN2201", 30.0),
        ],
    )
    c.executemany(
        """
        INSERT INTO hvdc_flows (trading_date, trading_period, period_start, poc_code, flow_direction, kwh)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            ("2026-10-01", 1, "2026-10-01 00:00:00", "BEN2201", "X", 600.0),
            ("2026-10-01", 1, "2026-10-01 00:00:00", "BEN2201", "I", 50.0),
            ("2026-10-01", 2, "2026-10-01 00:30:00", "BEN2201", "X", 700.0),
            ("2026-10-01", 2, "2026-10-01 00:30:00", "BEN2201", "I", 0.0),
        ],
    )
    c.commit()
    yield c
    c.close()


def test_generation_demand_half_hourly(conn):
    df = generation_demand_half_hourly(conn, "2026-10-01")
    assert list(df.columns) == ["generation_mwh", "demand_mwh"]
    assert len(df) == 2
    # TP1: generation 1000 + 500 = 1500 kWh = 1.5 MWh; demand 3000 kWh = 3.0 MWh
    assert df.iloc[0]["generation_mwh"] == 1.5
    assert df.iloc[0]["demand_mwh"] == 3.0
    # TP2: generation 2000 + 500 = 2.5 MWh; demand 4.0 MWh
    assert df.iloc[1]["generation_mwh"] == 2.5
    assert df.iloc[1]["demand_mwh"] == 4.0


def test_daily_generation_by_fuel(conn):
    df = daily_generation_by_fuel(conn)
    assert set(df.columns) == {"Hydro", "Wind"}
    assert len(df) == 1  # one day
    assert df.iloc[0]["Hydro"] == 3.0  # 3000 kWh
    assert df.iloc[0]["Wind"] == 1.0  # 1000 kWh


def test_daily_demand(conn):
    df = daily_demand(conn)
    assert df.iloc[0]["demand_mwh"] == 7.0  # 3000 + 4000 kWh


def test_spot_price_for_day(conn):
    df = spot_price_for_day(conn, "2026-10-01")
    assert df.loc[1, "price_nzd_per_mwh"] == 25.0
    assert df.loc[2, "price_nzd_per_mwh"] == 30.0


def test_available_dates(conn):
    assert available_dates(conn, "generation") == ["2026-10-01"]
    assert available_dates(conn, "spot_price") == ["2026-10-01"]


def test_price_spread_latest_period(conn):
    (td, tp), df = price_spread(conn)
    assert (td, tp) == ("2026-10-01", 2)  # TP2 is the latest in the fixture
    assert len(df) == 1
    assert df.iloc[0]["price_nzd_per_mwh"] == 30.0


def test_price_spread_explicit_period(conn):
    (td, tp), df = price_spread(conn, "2026-10-01", 1)
    assert (td, tp) == ("2026-10-01", 1)
    assert df.iloc[0]["price_nzd_per_mwh"] == 25.0


def test_hvdc_net_flow_half_hourly(conn):
    df = hvdc_net_flow_half_hourly(conn, "2026-10-01")
    # TP1: 600 - 50 = 550 kWh = 0.55 MWh; TP2: 700 - 0 = 0.70 MWh
    assert df.iloc[0]["hvdc_mwh"] == 0.55
    assert df.iloc[1]["hvdc_mwh"] == 0.70


def test_hvdc_net_flow_daily(conn):
    df = hvdc_net_flow_daily(conn)
    assert df.iloc[0]["hvdc_mwh"] == 1.25  # 0.55 + 0.70
