"""Central configuration for the Nodal ingest pipeline.

Everything here is constant for a v0 scaffold: paths, public data-source URLs,
schema column names, and the fuel-code normalisation map. Keeping them in one
place makes the pipeline easy to audit and easy to change when EMI's formats
drift (which they do — see docs/data-sources.md).
"""
from __future__ import annotations

from pathlib import Path

# --- Paths ------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "nodal.db"

# --- EMI data sources (free, public, no API key) ----------------------------
EMI_BASE = "https://www.emi.ea.govt.nz/Wholesale/Datasets"

# Generation output by plant: a WIDE csv (one row per plant per day) with
# half-hourly columns TP1..TP50, in kWh. `{period}` is formatted YYYYMM.
GENERATION_URL_TEMPLATE = EMI_BASE + "/Generation/Generation_MD/{period}_Generation_MD.csv"

# Final & interim energy (spot) prices: a LONG csv, one row per node per
# trading period, in $/MWh. Daily files named `{date}_FinalEnergyPrices.csv`
# (`_I` suffix while interim). `{date}` is formatted YYYYMMDD.
FINAL_PRICES_URL = EMI_BASE + "/DispatchAndPricing/FinalEnergyPrices"
FINAL_PRICES_FILE_TEMPLATE = "{date}_FinalEnergyPrices.csv"

# Grid offtake (demand/load) by point of connection: a WIDE csv, TP1..TP50
# (kWh). `{period}` is formatted YYYYMM, e.g. 202610. NOTE: despite the name,
# EMI's "Grid_export" (Flow_Direction 'X') is electricity *leaving the grid to
# consumers* — i.e. demand — while "Grid_import" (Flow 'I') is generation
# injected *into* the grid. See docs/data-sources.md.
DEMAND_URL_TEMPLATE = EMI_BASE + "/Metered_data/Grid_export/{period}_Grid_export.csv"

# HVDC link flow (Benmore BEN2201 <-> Haywards HAY2201): wide CSV, TP1..TP50
# (kWh). `{period}` is YYYYMM. Note the lowercase "flows" in the filename.
HVDC_URL_TEMPLATE = EMI_BASE + "/Metered_data/HVDC_Flows/{period}_HVDC_flows.csv"
HVDC_SOUTH = "BEN2201"  # South Island end of the link
HVDC_NORTH = "HAY2201"  # North Island end of the link

# Network supply points (NSP) table: maps every POC code to its island, zone,
# and network reporting region. Published as a daily snapshot; `{date}` is
# formatted YYYYMMDD, e.g. 20261201.
NSP_URL = EMI_BASE + "/MappingsAndGeospatial/NetworkSupplyPointsTable"
NSP_FILE_TEMPLATE = "{date}_NetworkSupplyPointsTable.csv"

# Transpower's 5 grid zones, and the two islands.
KNOWN_ZONES = {"UNI", "CNI", "LNI", "USI", "LSI"}
KNOWN_ISLANDS = {"NI", "SI"}

# --- Schema -----------------------------------------------------------------
REQUIRED_GENERATION_COLUMNS = [
    "Site_Code",
    "POC_Code",
    "Nwk_Code",
    "Gen_Code",
    "Fuel_Code",
    "Tech_Code",
    "Trading_Date",
]

REQUIRED_PRICE_COLUMNS = [
    "TradingDate",
    "TradingPeriod",
    "PointOfConnection",
    "DollarsPerMegawattHour",
]

REQUIRED_DEMAND_COLUMNS = [
    "POC",
    "Nwk_Code",
    "Generation_Type",
    "Trader",
    "Trading_Date",
]

REQUIRED_NSP_COLUMNS = [
    "Current flag",
    "POC code",
    "Island",
    "Zone",
    "Network reporting region",
]

REQUIRED_HVDC_COLUMNS = ["POC", "Flow_Direction", "Trading_Date"]

# Generation_MD.csv always carries TP1..TP50. Only TP1..TP48 are populated on a
# normal day (46 on NZ daylight-saving start, 50 on DST end). The trailing TP49
# and TP50 columns are usually empty — see docs/data-sources.md.
TRADING_PERIOD_COLUMNS = [f"TP{i}" for i in range(1, 51)]
MAX_TRADING_PERIODS = 50

# A reference grid exit point (Benmore, in the Waitaki Valley) used as a
# convenient single-number "spot price" for the status page. Any pricing node
# in FinalEnergyPrices.csv would work; BEN2201 is a common South Island reference.
REFERENCE_NODE = "BEN2201"

# --- Fuel-code normalisation -------------------------------------------------
# EMI's Generation_MD.csv has drifted between wordy and abbreviated fuel codes
# over the years (e.g. "Hydro" vs "HYD", "Geo" vs "GEO"). We canonicalise to a
# small, human-readable set. "ELE" (electricity) is emitted by grid-scale
# batteries (Tech_Code == "BAT").
FUEL_CODE_ALIASES: dict[str, str] = {
    "Coal": "Coal",
    "Diesel": "Diesel",
    "Gas": "Gas",
    "Hydro": "Hydro",
    "HYD": "Hydro",
    "Geo": "Geothermal",
    "GEO": "Geothermal",
    "Solar": "Solar",
    "SOL": "Solar",
    "Wind": "Wind",
    "WIN": "Wind",
    "Wood": "Wood",
    "ELE": "Electricity",
}
CANONICAL_FUEL_CODES = frozenset(FUEL_CODE_ALIASES.values())

# --- HTTP --------------------------------------------------------------------
USER_AGENT = "nodal/0.1 (personal educational project)"
