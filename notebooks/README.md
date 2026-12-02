# Notebooks

Exploratory Jupyter work lives here. Jupyter and matplotlib are **not** in
`requirements.txt` (they're only needed for notebooks), so install them when
you want to explore:

```bash
source .venv/bin/activate
pip install notebook matplotlib
cd ..            # run from the repository root
jupyter notebook
```

## Included

- [`01_explore_data.ipynb`](01_explore_data.ipynb) — a guided walkthrough of the
  data in `data/nodal.db`: generation vs demand, the island imbalance, HVDC
  flow, the fuel mix, and nodal price spread. Each section ends with questions
  to dig into.

## Ideas for more

- `02_price_analysis.ipynb` — price duration curves, price vs demand, node
  comparisons (e.g. `BEN2201` vs `OTA2201`).
- `03_dst_edge_cases.ipynb` — zoom into the 46/50-trading-period daylight-saving
  days and confirm the validator's expectations.
- `04_fuel_mix_over_time.ipynb` — hydro vs wind variability across months.
