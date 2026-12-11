"""The four real, published sample rows disclosed in Step 6 S2 ("Actual shareable source
extracts"), copied verbatim. These are genuine original records from the pinned
FreshRetailNet-50K release (Dingdong-Inc, CC BY 4.0, revision
c374e85975c82816c495acfa904cc55ab14a47d3) — not generated, not estimated.

They are NOT a substitute for the bulk files: four points (two consecutive days in March
for one series, two consecutive days in late June for the same series) are nowhere near
EXP-001's shared_lookback_days=28, so nothing in this project trains or evaluates a
forecasting candidate against this fixture — see ml/pipeline/baselines.py and
docs/OPERATING_INSTRUCTIONS.md. Its only legitimate use is to exercise the importer and
canonical-mapping code against real values end-to-end, in the complete absence of network
access to the bulk parquet files in this environment (see README "Known gaps").

Only `sale_amount` and the 06:22 window count are disclosed for these four rows — the
full 24-element hourly stockout array is NOT disclosed for them, so this module does not
invent one. Daily sales_observation rows are real; no availability_observation rows are
created from this fixture (see importer.ingest_disclosed_sample_fixture).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class DisclosedRow:
    source_file: str  # "train.parquet" | "eval.parquet"
    row_index: int  # zero-based, as given in Step 6
    encoded_store_ref: str
    encoded_product_ref: str
    event_date: date
    sale_amount: float
    stock_hour6_22_cnt: int


DISCLOSED_ROWS: list[DisclosedRow] = [
    DisclosedRow("train.parquet", 0, "store0", "product38", date(2024, 3, 28), 0.1, 0),
    DisclosedRow("train.parquet", 1, "store0", "product38", date(2024, 3, 29), 0.1, 1),
    DisclosedRow("eval.parquet", 0, "store0", "product38", date(2024, 6, 26), 0.2, 2),
    DisclosedRow("eval.parquet", 1, "store0", "product38", date(2024, 6, 27), 0.0, 0),
]
