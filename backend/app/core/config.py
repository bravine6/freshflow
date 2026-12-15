from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, model_validator

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(REPO_ROOT / ".env"), extra="ignore")

    database_url: str
    database_owner_url: str
    database_backup_url: str | None = None
    freshflow_env: str = "local"
    freshflow_secret_key: str
    freshflow_accounts_file: Path | None = None
    freshflow_static_dir: Path | None = None
    freshflow_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    freshflow_import_max_rows: int = Field(default=1_000_000, ge=1, le=1_000_000)

    @model_validator(mode="after")
    def secure_staging(self):
        if self.freshflow_env not in {"local", "test", "staging"}:
            raise ValueError("supported environments: local, test, staging (R0 only)")
        if self.freshflow_env == "staging":
            if self.freshflow_accounts_file is None or not self.freshflow_accounts_file.is_file():
                raise ValueError("staging requires FRESHFLOW_ACCOUNTS_FILE with individual access records")
            if len(self.freshflow_secret_key) < 32 or "CHANGE_ME" in self.freshflow_secret_key:
                raise ValueError("staging requires a secret key of at least 32 characters")
        return self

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
