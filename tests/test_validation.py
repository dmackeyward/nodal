"""Unit tests for the pure validation logic in ingest/validation.py."""
from __future__ import annotations

from datetime import date

from ingest.validation import (
    expected_trading_periods,
    is_valid_kwh,
    is_valid_trading_period,
    missing_columns,
    normalise_fuel_code,
    unknown_fuel_codes,
    validate_demand_records,
    validate_generation_records,
    validate_poc_mapping,
    validate_price_records,
)


# --- trading periods & daylight saving ---------------------------------------


def test_normal_day_has_48_periods():
    assert expected_trading_periods(date(2026, 8, 15)) == 48


def test_dst_start_day_has_46_periods():
    # NZ daylight saving starts on the last Sunday of September.
    assert expected_trading_periods(date(2026, 9, 27)) == 46


def test_dst_end_day_has_50_periods():
    # NZ daylight saving ends on the first Sunday of April.
    assert expected_trading_periods(date(2026, 4, 5)) == 50


# --- small predicates --------------------------------------------------------


def test_fuel_code_normalisation():
    assert normalise_fuel_code("HYD") == "Hydro"
    assert normalise_fuel_code("Hydro") == "Hydro"
    assert normalise_fuel_code("GEO") == "Geothermal"
    assert normalise_fuel_code("SOL") == "Solar"
    assert normalise_fuel_code("ELE") == "Electricity"


def test_unknown_fuel_code_passes_through_and_is_reported():
    assert normalise_fuel_code("XYZ") == "XYZ"
    assert unknown_fuel_codes(["Hydro", "XYZ", "HYD", "ABC"]) == ["ABC", "XYZ"]


def test_missing_columns():
    assert missing_columns(["A", "B"], ["A", "C"]) == ["C"]
    assert missing_columns(["A", "B"], ["A", "B"]) == []


def test_kwh_validation():
    assert is_valid_kwh(0) is True
    assert is_valid_kwh(100.5) is True
    assert is_valid_kwh(-1) is False
    assert is_valid_kwh(None) is False


def test_trading_period_bounds():
    assert is_valid_trading_period(1) is True
    assert is_valid_trading_period(50) is True
    assert is_valid_trading_period(0) is False
    assert is_valid_trading_period(51) is False


# --- dataset-level validation ------------------------------------------------


def _record(trading_date="2026-08-15", tp=1, fuel="Hydro", kwh=100.0):
    return {
        "trading_date": trading_date,
        "trading_period": tp,
        "fuel_code": fuel,
        "kwh": kwh,
    }


def test_generation_records_clean_data_is_ok():
    # A complete normal day: 48 half-hour periods, all valid.
    records = [_record(tp=tp) for tp in range(1, 49)]
    report = validate_generation_records(records)
    assert report.ok
    assert report.issues == []


def test_generation_records_negative_kwh_is_error():
    report = validate_generation_records([_record(kwh=-5.0)])
    assert not report.ok
    assert any(i.code == "negative_kwh" and i.severity == "error" for i in report.issues)


def test_generation_records_unknown_fuel_is_warning():
    report = validate_generation_records([_record(fuel="XYZ")])
    assert report.ok  # warnings do not block loading
    assert any(i.code == "unknown_fuel_code" and i.severity == "warning" for i in report.issues)


def test_generation_records_bad_trading_period_is_error():
    report = validate_generation_records([_record(tp=51)])
    assert not report.ok
    assert any(i.code == "bad_trading_period" for i in report.issues)


def test_generation_records_wrong_day_period_count_is_warning():
    # A normal day with a single period loaded -> period-count warning.
    report = validate_generation_records([_record(trading_date="2026-08-15", tp=1)])
    assert report.ok
    assert any(i.code == "unexpected_period_count" for i in report.issues)


def test_generation_records_bad_date_is_error():
    report = validate_generation_records([_record(trading_date="not-a-date")])
    assert not report.ok
    assert any(i.code == "bad_trading_date" for i in report.issues)


# --- price validation --------------------------------------------------------


def _price_record(trading_date="2026-11-30", tp=1, poc="BEN2201", price=50.0):
    return {
        "trading_date": trading_date,
        "trading_period": tp,
        "poc_code": poc,
        "price_nzd_per_mwh": price,
    }


def test_price_records_clean_data_is_ok():
    assert validate_price_records([_price_record()]).ok


def test_negative_price_is_allowed():
    # Negative prices are legal in NZ (curtailment / low demand).
    report = validate_price_records([_price_record(price=-12.5)])
    assert report.ok


def test_price_records_bad_period_is_error():
    report = validate_price_records([_price_record(tp=0)])
    assert not report.ok
    assert any(i.code == "bad_trading_period" for i in report.issues)


# --- demand validation -------------------------------------------------------


def _demand_record(trading_date="2026-08-15", tp=1, kwh=100.0):
    return {"trading_date": trading_date, "trading_period": tp, "kwh": kwh}


def test_demand_records_clean_full_day_is_ok():
    records = [_demand_record(tp=tp) for tp in range(1, 49)]
    report = validate_demand_records(records)
    assert report.ok
    assert report.issues == []


def test_demand_records_negative_kwh_is_error():
    report = validate_demand_records([_demand_record(kwh=-1.0)])
    assert not report.ok
    assert any(i.code == "negative_kwh" and i.severity == "error" for i in report.issues)


def test_demand_records_bad_period_is_error():
    report = validate_demand_records([_demand_record(tp=51)])
    assert not report.ok
    assert any(i.code == "bad_trading_period" for i in report.issues)


def test_demand_records_wrong_day_period_count_is_warning():
    report = validate_demand_records([_demand_record(trading_date="2026-08-15", tp=1)])
    assert report.ok
    assert any(i.code == "unexpected_period_count" for i in report.issues)


# --- POC -> region mapping validation ----------------------------------------


def _mapping_record(poc="BEN2201", island="SI", zone="USI", region="Waitaki (Network Waitaki)"):
    return {"poc_code": poc, "island": island, "zone": zone, "region": region}


def test_poc_mapping_valid_is_ok():
    assert validate_poc_mapping([_mapping_record()]).ok


def test_poc_mapping_missing_island_is_error():
    report = validate_poc_mapping([_mapping_record(island=None)])
    assert not report.ok
    assert any(i.code == "missing_island" for i in report.issues)


def test_poc_mapping_unknown_zone_is_warning():
    report = validate_poc_mapping([_mapping_record(zone="XYZ")])
    assert report.ok  # warnings do not block loading
    assert any(i.code == "unknown_zone" for i in report.issues)


def test_poc_mapping_empty_poc_is_error():
    report = validate_poc_mapping([_mapping_record(poc="")])
    assert not report.ok
    assert any(i.code == "empty_poc" for i in report.issues)
