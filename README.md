# ⚡ Nodal

[![CI](https://github.com/dmackeyward/nodal/actions/workflows/ci.yml/badge.svg)](https://github.com/dmackeyward/nodal/actions/workflows/ci.yml)

A personal, educational web dashboard that explores New Zealand's electricity
grid — how power is generated, where it flows, and what it costs.

Nodal is **not** a commercial product. It's how I'm learning New Zealand's
electricity market and grid while I move from manual QA into the energy sector,
and it doubles as a portfolio piece showing production-quality Python, a data
pipeline, and testing.

## Why "Nodal"

The name comes from the *nodal* pricing used in NZ's wholesale market: the grid
is split into ~250 pricing nodes (points of connection), and the price of
electricity at each node reflects local supply, demand, and transmission
constraints. That one idea — a single market, but a different price at every
node — is the heart of how NZ's grid works, and the heart of this project.

## What it does (v0)

- **Ingests** the Electricity Authority's public *generation by plant*,
  *grid offtake (demand)*, *HVDC flows*, and *final energy (spot) prices*
  datasets into a local SQLite database.
- **Validates** every load with a QA-first pipeline (negative kWh, unknown fuel
  codes, trading-period counts, daylight-saving edge cases).
- **Surfaces data status** two ways: a minimal **FastAPI** JSON endpoint and a
  **Streamlit** dashboard (last refresh, rows loaded, latest spot price,
  generation by fuel).
- **Tests** the validation logic with pytest.

## Tech stack

| Layer      | Choice                        | Why                                                        |
| ---------- | ----------------------------- | ---------------------------------------------------------- |
| Language   | Python 3.11+                  | one language end-to-end                                    |
| Storage    | SQLite (stdlib `sqlite3`)     | zero-config, perfect for a single-user dashboard           |
| Pipeline   | stdlib `csv` + `urllib`       | no heavy data frameworks for v0                            |
| Analysis   | pandas                        | chart-ready time-series aggregations (shared by UI + API)  |
| API        | FastAPI                       | clean JSON contract a future frontend can consume          |
| Dashboard  | Streamlit (v1)                | fastest path to a responsive, mobile-friendly UI           |
| Tests      | pytest                        | validates the QA-focused validation layer                  |
| Data       | Electricity Authority EMI     | authoritative NZ market data — free, public, no API key    |

## Architecture

```
nodal/
├── data/             # downloaded CSVs + SQLite (gitignored, regenerated)
├── ingest/           # pipeline: download → normalise → validate → load
│   ├── config.py     # URLs, paths, fuel-code mapping
│   ├── validation.py # pure, I/O-free validation (unit-tested)
│   ├── common.py     # SQLite schema + shared helpers
│   ├── generation.py # EMI generation CSV → SQLite (primary ingest)
│   ├── demand.py     # EMI grid export (demand) CSV → SQLite
│   ├── hvdc.py       # EMI HVDC link flow CSV → SQLite
│   ├── spot.py       # EMI final prices CSV → SQLite
│   └── mapping.py    # EMI NSP table → POC → island/zone/region
├── api/              # FastAPI — the stable JSON contract
├── analysis/         # chart-ready aggregations (pandas, shared by UI + API)
├── dashboard/        # Streamlit v1 UI (replaceable by React later)
├── notebooks/        # exploratory work (Jupyter optional)
├── docs/             # data-source quirks & schema notes
└── tests/            # pytest
```

The separation matters: **`api/` is the stable contract** a future React
frontend would call, while **`dashboard/` is a thin view** that reads the same
SQLite. Swapping Streamlit for React later means building a new view, not
re-architecting the pipeline.

## Quick start

Requires **Python 3.11+**.

```bash
# 1. clone
git clone <your-repo-url> && cd nodal

# 2. virtualenv
python3.11 -m venv .venv
source .venv/bin/activate                # Windows: .venv\Scripts\activate

# 3. install (either works)
pip install -r requirements.txt
#   ... or, for an editable/development install:
#   pip install -e ".[dev]"

# 4. ingest the data (generation, demand, HVDC, mapping, and spot prices)
python -m ingest.generation               # most recent completed month
python -m ingest.demand                   # grid demand by point of connection
python -m ingest.hvdc                     # HVDC link flow (south <-> north)
python -m ingest.mapping                  # POC → island/zone/region mapping
python -m ingest.spot                     # latest final spot prices

# 5. run the API (JSON status)
python -m uvicorn api.main:app --reload   # → http://127.0.0.1:8000/status

# 6. run the dashboard
streamlit run dashboard/app.py            # → http://localhost:8501

# 7. run the tests
python -m pytest -q
```

Or use the Makefile:

```bash
make install      # venv + pip install
make ingest       # load generation data
make demand       # load grid demand data
make hvdc         # load HVDC flow data
make mapping      # load POC → region mapping
make spot         # load spot prices
make test         # pytest
make api          # FastAPI (--reload)
make dashboard    # Streamlit
```

## What I'm learning

- **The market model** — real-time *nodal* pricing, interim vs final prices, and
  how ~250 pricing nodes interact.
- **Trading periods** — NZ settles the wholesale market in 48 half-hour periods
  a day; daylight saving makes for 46- and 50-period days, exactly the kind of
  edge case that breaks naive pipelines.
- **Data quality** — EMI's fuel codes drift (`Hydro`/`HYD`, `Geo`/`GEO`), and
  negative spot prices are legal in NZ (generation curtailment) while negative
  generation is physically impossible. QA instincts → explicit validation rules.
- **Clean engineering** — type hints, a pure validation module, idempotent
  loads, and an API/view separation that leaves room to grow.

Deeper reflection and interview-prep notes:
[`docs/learning-notes.md`](docs/learning-notes.md). A guided data walkthrough:
[`notebooks/01_explore_data.ipynb`](notebooks/01_explore_data.ipynb).

## Roadmap

- [x] Demand (grid load) data from EMI
- [x] CI (GitHub Actions) running the tests
- [x] Grid-zone / region mapping from EMI
- [x] Time-series charts
- [ ] Live EM6 spot + carbon feed (currently auth-gated — see docs)
- [ ] Node-level price maps
- [ ] React frontend consuming the FastAPI contract

## Data sources

- **Electricity Authority EMI** — generation by plant, demand, and wholesale
  prices ([emi.ea.govt.nz](https://www.emi.ea.govt.nz)). Free CSV datasets, no
  API key.
- **EM6** — live spot prices and carbon
  ([api.em6.co.nz](https://api.em6.co.nz)). See
  [`docs/data-sources.md`](docs/data-sources.md) for the current auth situation.

Full quirks and schema notes: [`docs/data-sources.md`](docs/data-sources.md).

---

Personal educational project. Not affiliated with Nodal Exchange or any energy
company.
