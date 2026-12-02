"""Pure, I/O-free validation logic for the Nodal pipeline.

QA-first design: functions return *structured issues* rather than raising on
the first problem, so a single ingest run can report every problem it finds
instead of dying on the first bad row. Nothing here touches the network, the
filesystem, or a database, which keeps the unit tests fast and deterministic.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Mapping

from ingest.config import (
    CANONICAL_FUEL_CODES,
    FUEL_CODE_ALIASES,
    KNOWN_ISLANDS,
    KNOWN_ZONES,
    MAX_TRADING_PERIODS,
)


@dataclass(frozen=True)
class ValidationIssue:
    """A single problem found while validating a dataset."""

    severity: str  # "error" | "warning"
    code: str  # machine-readable, e.g. "negative_kwh"
    message: str  # human-readable description
    example: str = ""  # an offending value / key, for quick triage


@dataclass
class ValidationReport:
    """A collection of issues with convenience helpers."""

    issues: list[ValidationIssue] = field(default_factory=list)

    def add(self, severity: str, code: str, message: str, example: str = "") -> None:
        self.issues.append(ValidationIssue(severity, code, message, example))

    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def __str__(self) -> str:
        if not self.issues:
            return "no issues"
        lines = [f"{len(self.errors)} error(s), {len(self.warnings)} warning(s)"]
        for issue in self.issues:
            suffix = f" (e.g. {issue.example})" if issue.example else ""
            lines.append(f"  [{issue.severity}] {issue.code}: {issue.message}{suffix}")
        return "\n".join(lines)


# --- small, testable predicates ---------------------------------------------


def is_known_fuel_code(fuel_code: str) -> bool:
    """True if a fuel code can be normalised to a canonical value."""
    return fuel_code in FUEL_CODE_ALIASES


def normalise_fuel_code(raw: str) -> str:
    """Map EMI's inconsistent fuel codes to a canonical name."""
    return FUEL_CODE_ALIASES.get(raw, raw)


def unknown_fuel_codes(fuel_codes: Iterable[str]) -> list[str]:
    """Return the set of fuel codes we cannot normalise, sorted."""
    return sorted({c for c in fuel_codes if c not in FUEL_CODE_ALIASES})


def missing_columns(header: Iterable[str], required: Iterable[str]) -> list[str]:
    """Return the required columns absent from a CSV header."""
    present = set(header)
    return [c for c in required if c not in present]


def is_valid_kwh(value: float | int | None) -> bool:
    """Generation output in kWh can never be negative."""
    return value is not None and value >= 0


def is_valid_trading_period(tp: int) -> bool:
    return 1 <= tp <= MAX_TRADING_PERIODS


# --- NZ daylight-saving trading-period counts --------------------------------


def _first_sunday(year: int, month: int) -> date:
    d = date(year, month, 1)
    while d.weekday() != 6:  # 6 == Sunday
        d += timedelta(days=1)
    return d


def _last_sunday(year: int, month: int) -> date:
    # Last day of `month`, then walk back to the nearest Sunday.
    if month == 12:
        d = date(year + 1, 1, 1)
    else:
        d = date(year, month + 1, 1)
    d -= timedelta(days=1)
    while d.weekday() != 6:
        d -= timedelta(days=1)
    return d


def expected_trading_periods(d: date) -> int:
    """Number of half-hour trading periods on a given NZ calendar date.

    A normal day has 48 periods. New Zealand daylight saving starts on the last
    Sunday of September (a 23-hour day -> 46 periods) and ends on the first
    Sunday of April (a 25-hour day -> 50 periods).
    """
    if d == _last_sunday(d.year, 9):
        return 46
    if d == _first_sunday(d.year, 4):
        return 50
    return 48


# --- dataset-level validation ------------------------------------------------


def validate_generation_records(records: Iterable[Mapping]) -> ValidationReport:
    """Validate normalised generation records.

    Records are expected to have already been canonicalised by
    `normalise_fuel_code`, so fuel codes are checked against the canonical set
    (`CANONICAL_FUEL_CODES`) rather than the raw aliases.

    Each record must have: trading_date (str), trading_period (int),
    fuel_code (str), kwh (float). Returns a report; *errors* block loading,
    *warnings* are informational.
    """
    report = ValidationReport()
    periods_by_day: dict[str, set[int]] = defaultdict(set)
    unknown_fuels: set[str] = set()

    for rec in records:
        fuel = rec["fuel_code"]
        tp = rec["trading_period"]
        kwh = rec["kwh"]
        td = rec["trading_date"]

        if fuel not in CANONICAL_FUEL_CODES:
            unknown_fuels.add(fuel)

        if not is_valid_kwh(kwh):
            report.add(
                "error",
                "negative_kwh",
                f"Negative or missing kWh on {td} TP{tp}",
                example=f"{rec.get('gen_code', '?')} = {kwh}",
            )

        if not is_valid_trading_period(tp):
            report.add(
                "error",
                "bad_trading_period",
                f"Trading period {tp} outside 1..{MAX_TRADING_PERIODS}",
                example=str(tp),
            )

        periods_by_day[td].add(tp)

    # Report each unrecognised fuel code once, not once per row.
    for fuel in sorted(unknown_fuels):
        report.add(
            "warning",
            "unknown_fuel_code",
            f"Fuel code '{fuel}' is not recognised; check docs/data-sources.md",
            example=fuel,
        )

    _add_day_period_count_issues(periods_by_day, report)
    return report


def validate_demand_records(records: Iterable[Mapping]) -> ValidationReport:
    """Validate normalised demand (grid offtake) records.

    Each record must have: trading_date (str), trading_period (int),
    kwh (float). Demand has no fuel dimension, but the same time-series
    invariants as generation apply (non-negative kWh, valid trading periods,
    DST-aware day lengths).
    """
    report = ValidationReport()
    periods_by_day: dict[str, set[int]] = defaultdict(set)

    for rec in records:
        td = rec["trading_date"]
        tp = rec["trading_period"]
        kwh = rec["kwh"]

        if not is_valid_kwh(kwh):
            report.add(
                "error",
                "negative_kwh",
                f"Negative or missing kWh on {td} TP{tp}",
                example=f"{rec.get('poc_code', '?')} = {kwh}",
            )

        if not is_valid_trading_period(tp):
            report.add(
                "error",
                "bad_trading_period",
                f"Trading period {tp} outside 1..{MAX_TRADING_PERIODS}",
                example=str(tp),
            )

        periods_by_day[td].add(tp)

    _add_day_period_count_issues(periods_by_day, report)
    return report


def _add_day_period_count_issues(
    periods_by_day: dict[str, set[int]], report: ValidationReport
) -> None:
    """Flag days whose trading-period count doesn't match the DST-aware count."""
    for td in sorted(periods_by_day):
        try:
            d = date.fromisoformat(td)
        except ValueError:
            report.add("error", "bad_trading_date", f"Unparseable trading date '{td}'", example=td)
            continue
        expected = expected_trading_periods(d)
        if len(periods_by_day[td]) != expected:
            report.add(
                "warning",
                "unexpected_period_count",
                f"{td} has {len(periods_by_day[td])} periods, expected {expected}",
                example=td,
            )


def validate_price_records(records: Iterable[Mapping]) -> ValidationReport:
    """Validate normalised spot-price records.

    Each record must have: trading_date (str), trading_period (int),
    price_nzd_per_mwh (float). Negative prices are legal in NZ (curtailment /
    low demand), so they are deliberately NOT rejected.
    """
    report = ValidationReport()

    for rec in records:
        tp = rec["trading_period"]
        price = rec["price_nzd_per_mwh"]

        if not is_valid_trading_period(tp):
            report.add(
                "error",
                "bad_trading_period",
                f"Trading period {tp} outside 1..{MAX_TRADING_PERIODS}",
                example=str(tp),
            )

        if price is None or price != price:  # price != price catches NaN
            report.add(
                "error",
                "bad_price",
                "Non-finite price value",
                example=f"{rec.get('poc_code', '?')} TP{tp} = {price}",
            )

    return report


def validate_poc_mapping(records: Iterable[Mapping]) -> ValidationReport:
    """Validate normalised POC -> region mapping records.

    Each record must have: poc_code (str), island (str), zone (str|None),
    region (str|None). A missing island is an error (every supply point has
    one); an unexpected island/zone is a warning (a new value may have been
    introduced upstream).
    """
    report = ValidationReport()

    for rec in records:
        poc = rec["poc_code"]
        island = rec["island"]
        zone = rec["zone"]

        if not poc:
            report.add("error", "empty_poc", "POC code is empty")
            continue

        if not island:
            report.add("error", "missing_island", f"No island for POC '{poc}'", example=poc)
        elif island not in KNOWN_ISLANDS:
            report.add(
                "warning",
                "unknown_island",
                f"Island '{island}' not in {sorted(KNOWN_ISLANDS)}",
                example=poc,
            )

        if zone and zone not in KNOWN_ZONES:
            report.add(
                "warning",
                "unknown_zone",
                f"Zone '{zone}' not in {sorted(KNOWN_ZONES)}",
                example=poc,
            )

    return report
