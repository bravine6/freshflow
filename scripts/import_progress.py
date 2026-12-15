#!/usr/bin/env python3
"""Show how far a running bulk import has got, from a second terminal.

    .venv/bin/python scripts/import_progress.py            (Windows: .venv\\Scripts\\python.exe ...)

Rows written by an import only become visible to other connections when its file
finishes (one transaction per file), so this reports on-disk table size, which grows
while the import runs.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import text  # noqa: E402

from app.core.db import owner_engine  # noqa: E402

with owner_engine.connect() as conn:
    sizes = conn.execute(text(
        "SELECT pg_size_pretty(pg_total_relation_size('sales_observation')), "
        "pg_size_pretty(pg_total_relation_size('availability_observation'))"
    )).one()
    print(f"on disk (grows during an import): daily sales {sizes[0]}, hourly stock flags {sizes[1]}")
print("Run it again in a minute: if the numbers grew, the import is moving. Each file prints its summary when it finishes.")
