"""Ensures the repo root (parent of backend/) is importable so `app.*` modules can import
the sibling `ml.*` package (e.g. app.services.importer -> ml.pipeline.mapping) regardless
of which entry point (uvicorn, alembic, a script, pytest) started the process."""
import sys
from pathlib import Path

_repo_root = Path(__file__).resolve().parents[2]
if str(_repo_root) not in sys.path:
    sys.path.insert(0, str(_repo_root))
