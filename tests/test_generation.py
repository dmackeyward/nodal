"""Integration tests for ingest/generation.py (normalise + load) without network."""
from __future__ import annotations

from ingest import generation
from ingest.common import get_connection
from ingest.validation import validate_generation_records


def _raw_rows():
    """Two plants on the same day, with a couple of populated periods each."""
    return [
        {
            "Site_Code": "ARA",
            "POC_Code": "ARA2201",
            "Nwk_Code": "MRPL",
            "Gen_Code": "aratiatia",
            "Fuel_Code": "Hydro",
            "Tech_Code": "Hydro",
            "Trading_Date": "2025-12-01",
            "TP1": "100",
            "TP2": "200",
            "TP3": "",  # empty -> should be skipped
        },
        {
            "Site_Code": "BEN",
            "POC_Code": "BEN2201",
            "Nwk_Code": "TWZ",
            "Gen_Code": "benmore",
            "Fuel_Code": "HYD",  # legacy code -> canonicalised to "Hydro"
            "Tech_Code": "Hydro",
            "Trading_Date": "2025-12-01",
            "TP1": "50",
            "TP2": "",
        },
    ]


def test_normalise_pivots_wide_to_long():
    records = generation.normalise(_raw_rows())
    # 3 populated periods in total (2 for the first plant, 1 for the second).
    assert len(records) == 3
    assert [r["trading_period"] for r in records] == [1, 2, 1]


def test_normalise_skips_empty_periods_and_canonicalises_fuel():
    records = generation.normalise(_raw_rows())
    assert all(r["fuel_code"] == "Hydro" for r in records)
    assert all(r["kwh"] > 0 for r in records)
    # period_start for TP2 is 00:30.
    assert records[1]["period_start"] == "2025-12-01 00:30:00"


def test_normalised_records_pass_validation():
    records = generation.normalise(_raw_rows())
    report = validate_generation_records(records)
    # Period-count warnings are expected here (we only loaded a slice of the day).
    assert report.ok
    assert all(i.severity == "warning" for i in report.issues)


def test_load_roundtrip_to_sqlite(tmp_path):
    db = tmp_path / "test.db"
    records = generation.normalise(_raw_rows())

    conn = get_connection(db)
    generation.load(conn, records)

    count = conn.execute("SELECT COUNT(*) FROM generation").fetchone()[0]
    assert count == len(records)

    # Re-loading is idempotent thanks to INSERT OR REPLACE + the unique key.
    generation.load(conn, records)
    count_after = conn.execute("SELECT COUNT(*) FROM generation").fetchone()[0]
    assert count_after == count
    conn.close()
