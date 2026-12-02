"""Integration tests for ingest/demand.py (normalise + load) without network."""
from __future__ import annotations

from ingest import demand
from ingest.common import get_connection
from ingest.validation import validate_demand_records


def _raw_rows():
    return [
        {
            "POC": "ABY0111",
            "Nwk_Code": "ALPE",
            "Generation_Type": "GN",
            "Trader": "TPNZ",
            "Trading_Date": "2025-12-01",
            "TP1": "1039.0",
            "TP2": "1766.0",
            "TP3": "",  # empty -> skipped
        },
        {
            "POC": "BEN2201",
            "Nwk_Code": "TWZ",
            "Generation_Type": "GD",
            "Trader": "MRPL",
            "Trading_Date": "2025-12-01",
            "TP1": "50",
            "TP2": "",
        },
    ]


def test_normalise_pivots_wide_to_long():
    records = demand.normalise(_raw_rows())
    assert len(records) == 3
    assert [r["trading_period"] for r in records] == [1, 2, 1]


def test_normalise_preserves_metadata_and_period_start():
    records = demand.normalise(_raw_rows())
    assert records[0]["poc_code"] == "ABY0111"
    assert records[0]["generation_type"] == "GN"
    assert records[0]["trader"] == "TPNZ"
    assert records[0]["kwh"] == 1039.0
    assert records[1]["period_start"] == "2025-12-01 00:30:00"


def test_normalised_records_pass_validation():
    records = demand.normalise(_raw_rows())
    report = validate_demand_records(records)
    assert report.ok
    assert all(i.severity == "warning" for i in report.issues)


def test_load_roundtrip_to_sqlite(tmp_path):
    db = tmp_path / "test.db"
    records = demand.normalise(_raw_rows())

    conn = get_connection(db)
    demand.load(conn, records)

    count = conn.execute("SELECT COUNT(*) FROM demand").fetchone()[0]
    assert count == len(records)

    # Re-loading is idempotent thanks to INSERT OR REPLACE + the unique key.
    demand.load(conn, records)
    count_after = conn.execute("SELECT COUNT(*) FROM demand").fetchone()[0]
    assert count_after == count
    conn.close()
