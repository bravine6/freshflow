from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(REPO_ROOT / ".env"), extra="ignore")

    database_url: str
    database_owner_url: str
    database_backup_url: str | None = None  # read-only BYPASSRLS role for pg_dump (Step 10)
    freshflow_env: str = "local"  # local | staging | production
    # Comma-separated browser origins allowed to call the API (dev server by default).
    freshflow_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    # Folder holding the built frontend (frontend/dist). When set, the API process also
    # serves the interface, so staging runs as one process plus PostgreSQL.
    freshflow_static_dir: str | None = None
    freshflow_secret_key: str

    hf_dataset_repo: str = "Dingdong-Inc/FreshRetailNet-50K"
    hf_dataset_revision: str = "c374e85975c82816c495acfa904cc55ab14a47d3"
    # The published repo stores both files under data/ (its README config:
    # data_files path data/train.parquet, data/eval.parquet), not at the repo root.
    hf_dataset_path_prefix: str = "data/"

    # Real published facts about the two source files (Step 6 S2), used to register
    # source_file rows even before/without bytes being retrieved. These are not invented —
    # they are the publisher's own disclosed digests, copied verbatim from Step 6.
    hf_train_sha256: str = "6706832db892bbae4969c19d87e07975d2543d2ba7d7d4756360654785de5a3d"
    hf_train_bytes: int = 106_436_287
    hf_train_rows: int = 4_500_000
    hf_eval_sha256: str = "1b118840664280c6b88bffc84c80ee1f54c05d911e354b7599e5da10995e960e"
    hf_eval_bytes: int = 8_440_124
    hf_eval_rows: int = 350_000


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
