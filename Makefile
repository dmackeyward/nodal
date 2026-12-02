# Nodal — convenience targets (all run from the repository root).
# `make install` bootstraps a Python 3.11 venv and installs dependencies.
PY := .venv/bin/python

.PHONY: install dev ingest spot demand hvdc mapping test api dashboard

install:
	python3.11 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements.txt

dev:
	python3.11 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -e ".[dev]"

ingest:
	$(PY) -m ingest.generation

spot:
	$(PY) -m ingest.spot

demand:
	$(PY) -m ingest.demand

hvdc:
	$(PY) -m ingest.hvdc

mapping:
	$(PY) -m ingest.mapping

test:
	$(PY) -m pytest -q

api:
	$(PY) -m uvicorn api.main:app --reload

dashboard:
	.venv/bin/streamlit run dashboard/app.py
