# Data sources & quirks

Notes discovered while wiring up the v0 pipeline. Keeping them here so the
"why" behind the validation rules survives longer than a code comment.

## 1. Electricity Authority EMI — generation by plant

**Source:** `https://www.emi.ea.govt.nz/Wholesale/Datasets/Generation/Generation_MD/{YYYYMM}_Generation_MD.csv`

Free, public, no API key. One monthly file per `YYYYMM` (e.g. `202512`).

### Format

- **Wide CSV**, 57 columns: `Site_Code, POC_Code, Nwk_Code, Gen_Code, Fuel_Code,
  Tech_Code, Trading_Date, TP1 … TP50`.
- One row per **plant per day**; the `TPn` columns hold half-hourly output.
- **Units are kilowatt-hours (kWh)** per trading period.
- Values can be `0` (plant not generating that period) but are never negative.

### Trading periods & daylight saving

- A **normal day has 48** half-hour trading periods. `TP1` starts at midnight,
  `TP2` at 00:30, and so on.
- On the day NZ daylight saving **starts** (last Sunday of September) the clock
  jumps forward an hour, so there are only **46** periods.
- On the day it **ends** (first Sunday of April) the clock falls back, so there
  are **50** periods.
- The monthly file **always contains `TP1`–`TP50` columns**, but `TP49`/`TP50`
  are empty on normal days (trailing commas). The pipeline drops empty cells
  rather than loading them as `0`.
- `Trading_Date` is the calendar date the injections occurred on, in NZ time.

### Fuel-code drift (the QA gotcha)

`Fuel_Code` has drifted between wordy and abbreviated codes over the years:

| Raw value(s)          | Canonical (our table) |
| --------------------- | --------------------- |
| `Hydro`, `HYD`        | `Hydro`               |
| `Geo`, `GEO`          | `Geothermal`          |
| `Solar`, `SOL`        | `Solar`               |
| `Wind`, `WIN`         | `Wind`                |
| `ELE`                 | `Electricity`         |
| `Coal`, `Gas`, `Diesel`, `Wood` | unchanged  |

- `ELE` is **electricity from grid-scale batteries** — confirmed by
  `Tech_Code == "BAT"` (e.g. `rotohiko` at `HLY0331`, `ruakākā_energy_park` at
  `BRB0331`).
- The normalisation map lives in `ingest/config.py` (`FUEL_CODE_ALIASES`), and
  `ingest/validation.py` flags any code *not* in the map as an
  `unknown_fuel_code` warning.

### One plant, two owners (the `Nwk_Code` split)

A single `POC_Code` + `Gen_Code` can appear on **multiple rows with different
`Nwk_Code`** values. For example, Arapuni at `ARI1102` reports part of its output
under `Nwk_Code = "MRPL"` (Meridian) and part under `"POCO"` (Pioneer). Both
rows are valid and must be kept, so the database's natural key includes
`nwk_code` — a key without it silently drops ~half of those plants' output.

## 2. Electricity Authority EMI — final energy (spot) prices

**Source:** `https://www.emi.ea.govt.nz/Wholesale/Datasets/DispatchAndPricing/FinalEnergyPrices/{YYYYMMDD}_FinalEnergyPrices.csv`

Free, public, no API key. One file per day.

### Format

- **Long CSV**, 4 columns:
  `TradingDate, TradingPeriod, PointOfConnection, DollarsPerMegawattHour`.
- One row per **pricing node per trading period**, in **$/MWh**.
- ~246 distinct pricing nodes (e.g. `BEN2201` Benmore, `OTA2201` Otahuhu).
- **Interim** files carry an `_I` suffix (`…_FinalEnergyPrices_I.csv`) and are
  replaced by final files once prices are declared final (by 2pm the following
  business day). `ingest/spot.py` walks back from today to find the newest
  final file.

### Quirks

- **Negative prices are legal** in NZ (generation curtailment / low demand), so
  the price validator deliberately does *not* reject them — unlike generation,
  where negative kWh is impossible.
- There is no "one" spot price: the price differs per node. `BEN2201` (Benmore)
  is used as the reference node for the status page's single-number readout.

## 3. Electricity Authority EMI — grid import (demand)

**Source:** `https://www.emi.ea.govt.nz/Wholesale/Datasets/Metered_data/Grid_import/{YYYYMM}_Grid_import.csv`

Free, public, no API key. One monthly file per `YYYYMM` — the demand/load
counterpart to the generation dataset.

### Format

- **Wide CSV**, 58 columns: `POC, Nwk_Code, Generation_Type, Trader,
  Unit_Measure, Flow_Direction, Status, Trading_Date, TP1 … TP50`.
- One row per **point of connection per day**, with half-hourly **kWh** values.
- `Flow_Direction` is `I` (import) throughout; `Status` is `F` (final);
  `Unit_Measure` is `kWh`.
- `Generation_Type` classifies the metering — observed values `GD`, `GG`, `GN`
  (grid direct / grid generation / grid network) — and `Trader` is the
  participant code (12 distinct in a recent month).

### Quirks

- The natural key `(Trading_Date, POC, Nwk_Code)` is **unique** in practice, so
  the `demand` table uses it (plus `trading_period`) and keeps `Generation_Type`
  and `Trader` as informative metadata.
- Same half-hourly / daylight-saving behaviour as generation (48/46/50 periods),
  so the demand validator reuses the shared period-count check.

## 4. EM6 — live spot prices & carbon (JSON feed)

**Source:** `https://api.em6.co.nz/ords/em6/data_api`

- Historically a **free, no-key** JSON feed for live regional spot prices and
  carbon intensity.
- **As of December 2026 the endpoints return HTTP 401** (`{"message":
  "Unauthorized"}`). EM6's integration guide now documents authentication via
  an AWS API Gateway + Cognito token.
- **Consequence for v0:** the "current spot price" is sourced from EMI's
  `FinalEnergyPrices` CSV instead (authoritative final prices, no key).
- **Roadmap:** revisit EM6 (possibly needs a free account/token) to add a truly
  *live* price and carbon signal.

## Source links

- EMI datasets index: <https://www.emi.ea.govt.nz/Wholesale/Datasets>
- EMI generation by plant: <https://www.emi.ea.govt.nz/Wholesale/Datasets/Generation/Generation_MD>
- EMI final energy prices: <https://www.emi.ea.govt.nz/Wholesale/Datasets/DispatchAndPricing/FinalEnergyPrices>
- EMI grid import (demand): <https://www.emi.ea.govt.nz/Wholesale/Datasets/Metered_data/Grid_import>
- EM6 integration guide (PDF): <https://www.ems.co.nz/documents/810/Em6_API_Integration_Guide_1.19.pdf>
