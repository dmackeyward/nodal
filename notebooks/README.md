# Notebooks

Exploratory Jupyter work lives here. Jupyter is **not** in `requirements.txt`
(keep the v0 footprint small); add it when you need it:

```bash
source .venv/bin/activate
pip install notebook
jupyter notebook
```

Suggested first notebooks:

- `01_explore_generation.ipynb` — load `data/nodal.db`, plot generation by fuel
  over a month, confirm the 46/48/50 trading-period daylight-saving behaviour.
- `02_explore_prices.ipynb` — compare prices across a few pricing nodes
  (e.g. `BEN2201` vs `OTA2201`) and look for negative-price events.
