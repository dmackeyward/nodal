"""Nodal ingest package: download -> normalise -> validate -> load.

Entry points (run from the repository root):

    python -m ingest.generation   # EMI generation-by-plant CSV -> SQLite
    python -m ingest.spot         # EMI final energy (spot) prices -> SQLite
"""

__version__ = "0.1.0"
