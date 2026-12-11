"""The R0/R1 release boundary, restated at every gate across Steps 1-8 (BR-001, BR-013,
BR-015, BR-020): no retailer has been recruited (EVD-002: "Confirmed: No retailer
currently participating"), so R1 (operational/retailer purchasing) stays structurally
blocked. R0 (public-data research) is the only release this deployment can serve.

A single shared constant so platform.py, recommendations.py and exports.py cannot drift
into saying this three slightly different ways.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.enums import StockReconciliationStatus
from app.models.retailer_masters import BusinessSettingVersion, Store, Supplier, SupplierProductTerm
from app.models.stock import StockReconciliation

R1_BLOCKED_REASON = (
    "r1_blocked: no retailer has been recruited for this deployment (EVD-002: 'Confirmed: No retailer "
    "currently participating'). R1 operational purchasing -- recommendations, override, approval and "
    "export -- requires a recruited retailer with a provisioned store, supplier terms and reconciled "
    "stock, none of which exist yet. This deployment can only serve R0: public-data (FreshRetailNet-50K) "
    "research forecast review."
)
EVIDENCE_ID = "EVD-002"
RELEASE_MODE = "R0"


@dataclass(frozen=True)
class ReadinessCheck:
    """One real, individually-recomputed R1 precondition. `met`/`real_count` come from an
    actual query against the real (currently-empty) tables each request -- never a cached
    or hardcoded verdict -- so this flips the moment a real row exists, with no code
    change. `real_count=None` marks the one precondition (a retailer being recruited at
    all) that has no corresponding table to count rows in: it is a business-development
    fact recorded nowhere in this schema, not a computed zero (BR-013: an absence is never
    represented the same way as a genuine zero-row result)."""

    key: str
    label: str
    met: bool
    real_count: int | None
    owner: str
    note: str


def compute_r1_readiness(db: Session, organisation_id: uuid.UUID) -> list[ReadinessCheck]:
    store_count = db.execute(select(func.count()).select_from(Store).where(Store.organisation_id == organisation_id)).scalar_one()
    supplier_count = db.execute(select(func.count()).select_from(Supplier).where(Supplier.organisation_id == organisation_id)).scalar_one()
    terms_count = db.execute(
        select(func.count()).select_from(SupplierProductTerm).where(SupplierProductTerm.organisation_id == organisation_id)
    ).scalar_one()
    reconciled_count = db.execute(
        select(func.count()).select_from(StockReconciliation).where(
            StockReconciliation.organisation_id == organisation_id,
            StockReconciliation.status == StockReconciliationStatus.RECONCILED,
        )
    ).scalar_one()

    return [
        ReadinessCheck(
            key="retailer_recruited",
            label="Retailer recruited",
            met=False,
            real_count=None,
            owner="Business development / retailer onboarding (outside this deployment's scope)",
            note=f"{EVIDENCE_ID}: 'Confirmed: No retailer currently participating'. Nothing below this line can "
                 "become real until this is true -- it has no table of its own to count rows in.",
        ),
        ReadinessCheck(
            key="store_provisioned",
            label="Store provisioned",
            met=store_count > 0,
            real_count=store_count,
            owner="Retailer data owner",
            note=f"real COUNT(*) FROM store for this organisation: {store_count}.",
        ),
        ReadinessCheck(
            key="supplier_terms_agreed",
            label="Supplier terms agreed",
            met=terms_count > 0,
            real_count=terms_count,
            owner="Buyer / supplier relationship owner",
            note=f"real COUNT(*) FROM supplier (={supplier_count}) and supplier_product_term (={terms_count}) "
                 "for this organisation.",
        ),
        ReadinessCheck(
            key="stock_reconciled",
            label="Stock reconciled at least once",
            met=reconciled_count > 0,
            real_count=reconciled_count,
            owner="Receiving / stock staff",
            note=f"real COUNT(*) FROM stock_reconciliation WHERE status='reconciled' for this organisation: {reconciled_count}.",
        ),
    ]


def is_trading_calendar_configured(db: Session, organisation_id: uuid.UUID) -> bool:
    """A real, non-draft business_setting_version of kind 'trading_calendar' exists for
    this organisation. Currently always False in this deployment (no store, so nothing to
    attach a calendar to) -- but computed, not hardcoded, so health.py's pipeline view and
    platform.py's readiness view can never silently disagree."""
    row = db.execute(
        select(func.count()).select_from(BusinessSettingVersion).where(
            BusinessSettingVersion.organisation_id == organisation_id,
            BusinessSettingVersion.setting_kind == "trading_calendar",
            BusinessSettingVersion.is_draft.is_(False),
        )
    ).scalar_one()
    return row > 0
