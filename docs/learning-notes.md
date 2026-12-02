# Learning notes — my NZ electricity journey

> This is a living document. It's where I turn "I built a thing" into "here's
> what I understand and can explain". It's also my interview-prep notes.
>
> Personal educational project. Not affiliated with Nodal Exchange or any
> energy company.

## Why I'm doing this

I'm a software developer moving from manual QA into NZ's energy sector. Nodal
is how I learn the domain *and* prove I can ship production-quality software.
The code is the artefact; this document is the reflection.

_[Add your own two or three sentences here about what drew you to energy — e.g.
"the sector is undergoing a once-in-a-generation transition…", "I want work
that has a physical, real-world impact…"]_

## What I now understand about the market and grid

- **Nodal pricing.** There isn't one electricity price — there are ~250, one per
  pricing node. A node's price reflects local supply, demand, and transmission
  constraints. The same half-hour can be `$25/MWh` at one node and `$33/MWh` at
  another.
- **Trading periods.** The wholesale market settles in 48 half-hour periods a
  day. Daylight saving makes 46-period days (spring) and 50-period days
  (autumn) — the kind of edge case that breaks naive time-series code.
- **Interim vs final prices.** Dispatch prices are produced in real time, then
  interim (time-weighted average), then **final** by 2pm the next business day.
  Settlement happens on final prices.
- **The island imbalance.** The South Island generates a hydro surplus; the
  North Island runs a deficit. The **HVDC link** (Benmore → Haywards) carries
  the difference north. In the data: South generates ~1.78 TWh / consumes
  ~1.18 TWh; North generates ~1.62 TWh / consumes ~1.93 TWh; the link moves
  ~0.5 TWh north, with losses on the way.
- **Generation must balance demand** (plus losses). NZ has no international
  interconnector, so the grid balances itself every half-hour.

## What my QA background taught me to catch

The data sources are full of traps that a "happy path" engineer would miss. I
found (and encoded as validation rules) several real ones:

- **`Grid_import` vs `Grid_export` naming** — EMI names these from the *grid's*
  perspective. I initially built "demand" from `Grid_import` (which is actually
  generation injected into the grid) and only caught it by cross-checking a
  single plant (`KAW2201`) that appeared identically in both. **Lesson: cross-
  check totals against a second independent dataset.**
- **Fuel-code drift** — `Hydro`/`HYD`, `Geo`/`GEO`, `Solar`/`SOL`, `Wind`/`WIN`,
  and `ELE` (battery storage) all mean the same things. Normalised + validated.
- **`Nwk_Code` splits** — one plant's output can be split across two network
  owners (e.g. `MRPL` + `POCO` at Arapuni). A natural key missing `nwk_code`
  silently dropped ~9k rows before I caught it.
- **Negative values** — negative *generation* is impossible, but negative
  *prices* are legal (curtailment). Two different validation rules.
- **Case-sensitive filenames** — `HVDC_flows.csv` (lowercase `flows`) 404s with
  the capital-F version.

_[Add any quirks you found yourself, and what each one taught you.]_

## How I'd explain this project in an interview (60 seconds)

"While transitioning into the energy sector I built Nodal, a dashboard that
explores NZ's electricity grid using the Electricity Authority's public
datasets. It ingests generation, demand, HVDC flows, spot prices, and a
point-of-connection → region mapping into SQLite, with a QA-first validation
layer and pytest. The thing I'm most proud of: the pipeline automatically
reconciles the physical story — the South Island's hydro surplus flows north
across the HVDC link to meet the North Island's deficit — so I can *see* the
grid balancing itself, not just store rows. FastAPI exposes a stable JSON
contract, so a React frontend can replace the Streamlit dashboard later."

_[Rewrite in your own voice. The specifics (HVDC, island balance, the naming
trap) are your evidence that you actually understand the domain, not just that
you can wire up an API.]_

## What I want to learn next

- [ ] How the HVDC link is dispatched (why it flows south → north, and when it reverses)
- [ ] Real-time dispatch vs final prices (the EM6 live feed, once I have a token)
- [ ] Reserve markets and frequency keeping
- [ ] How the Code governs settlement (Part 13)

_[Fill in your own list.]_

## Links

- Data-source quirks: [`docs/data-sources.md`](data-sources.md)
- Code walkthrough: [`notebooks/01_explore_data.ipynb`](../notebooks/01_explore_data.ipynb)
- Repo: <https://github.com/dmackeyward/nodal>
