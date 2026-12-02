"""Integration tests for ingest/mapping.py (normalise + load) without network."""
from __future__ import annotations

from ingest import mapping
from ingest.common import get_connection
from ingest.validation import validate_poc_mapping


def _raw_rows():
    # Two current NSP rows for the same POC (split across network participants),
    # plus one non-current row that must be filtered out.
    return [
        {
            "Current flag": "1",
            "POC code": "ARI1102",
            "Island": "NI",
            "Zone": "CNI",
            "Network reporting region": "Waikato (WEL Networks)",
        },
        {
            "Current flag": "1",
            "POC code": "ARI1102",
            "Island": "NI",
            "Zone": "CNI",
            "Network reporting region": "Waikato (WEL Networks)",
        },
        {
            "Current flag": "0",
            "POC code": "OLD0001",
            "Island": "NI",
            "Zone": "CNI",
            "Network reporting region": "Old region",
        },
        {
            "Current flag": "1",
            "POC code": "BEN2201",
            "Island": "SI",
            "Zone": "USI",
            "Network reporting region": "Waitaki (Network Waitaki)",
        },
    ]


def test_normalise_filters_non_current_and_collapses_duplicates():
    records = mapping.normalise(_raw_rows())
    pocs = {r["poc_code"]: r for r in records}
    assert set(pocs) == {"ARI1102", "BEN2201"}  # OLD0001 filtered out
    assert pocs["ARI1102"]["island"] == "NI"
    assert pocs["BEN2201"]["island"] == "SI"
    assert pocs["BEN2201"]["zone"] == "USI"


def test_resolve_prefers_non_empty_then_sorted():
    assert mapping._resolve({""}) is None
    assert mapping._resolve({"", "UNI"}) == "UNI"
    assert mapping._resolve({"CNI", "UNI"}) == "CNI"  # sorted-first


def test_normalised_records_pass_validation():
    report = validate_poc_mapping(mapping.normalise(_raw_rows()))
    assert report.ok


def test_load_is_a_full_snapshot(tmp_path):
    db = tmp_path / "test.db"
    records = mapping.normalise(_raw_rows())

    conn = get_connection(db)
    mapping.load(conn, records)
    assert conn.execute("SELECT COUNT(*) FROM poc_mapping").fetchone()[0] == 2

    # Re-loading replaces the whole mapping (full snapshot, no duplicates).
    mapping.load(conn, records)
    assert conn.execute("SELECT COUNT(*) FROM poc_mapping").fetchone()[0] == 2
    conn.close()
