"""Integration tests for ingest/hvdc.py (normalise + load) without network."""
from __future__ import annotations

from ingest import hvdc
from ingest.common import get_connection
from ingest.validation import validate_demand_records


def _raw_rows():
    return [
        {
            "POC": "BEN2201",
            "Flow_Direction": "X",
            "Trading_Date": "2025-12-01",
            "TP1": "100",
            "TP2": "200",
            "TP3": "",  # empty -> skipped
        },
        {
            "POC": "BEN2201",
            "Flow_Direction": "I",
            "Trading_Date": "2025-12-01",
            "TP1": "10",
            "TP2": "",
        },
    ]


def test_normalise_pivots_wide_to_long_and_keeps_direction():
    records = hvdc.normalise(_raw_rows())
    assert len(records) == 3
    assert [r["trading_period"] for r in records] == [1, 2, 1]
    assert {(r["flow_direction"], r["kwh"]) for r in records} == {
        ("X", 100.0),
        ("X", 200.0),
        ("I", 10.0),
    }


def test_normalised_records_pass_validation():
    report = validate_demand_records(hvdc.normalise(_raw_rows()))
    assert report.ok
    assert all(i.severity == "warning" for i in report.issues)


def test_load_roundtrip_to_sqlite(tmp_path):
    db = tmp_path / "test.db"
    records = hvdc.normalise(_raw_rows())

    conn = get_connection(db)
    hvdc.load(conn, records)

    count = conn.execute("SELECT COUNT(*) FROM hvdc_flows").fetchone()[0]
    assert count == len(records)

    # Re-loading is idempotent (INSERT OR REPLACE + unique key).
    hvdc.load(conn, records)
    assert conn.execute("SELECT COUNT(*) FROM hvdc_flows").fetchone()[0] == count
    conn.close()
