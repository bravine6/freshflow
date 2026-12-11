"""Step 6 ERD-02/ERD-03 "Retailer masters and settings" / "Stock, freshness and
reconciliation": real GET-list endpoints over the real store/supplier/
supplier_product_term/business_setting_version/stock_lot/stock_reconciliation tables.

Every one of these is R1-only (app/models/retailer_masters.py, stock.py docstrings): the
tables and columns are real and migrated, but this deployment has recruited no retailer
(EVD-002), so every list here is honestly empty -- a real zero-row SELECT, never a
hardcoded placeholder. That distinction matters (BR-013): these are real, re-checkable
queries, so the moment a real row exists (outside this build's scope), these endpoints
return it with no code change, which a hardcoded "always []" stub could never do.

No write endpoints are defined here. Creating a store/supplier/stock row through a demo
UI with no real retailer relationship behind it would itself be the kind of manufactured
business record Steps 1-8 have consistently refused to produce (BR-001/013/015/020) --
that is a deliberate omission, not an oversight. Task #12's write-side work (recommendation
review/override/approval/export, receiving/waste) lives in recommendations.py, exports.py
and receiving.py, each gated by a real precondition check (see app/core/release.py).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_principal
from app.core.db import get_db
from app.models.retailer_masters import BusinessSettingVersion, Store, Supplier, SupplierProductTerm
from app.models.stock import StockLot, StockReconciliation
from app.schemas.masters import (
    BusinessSettingVersionOut,
    StockLotOut,
    StockReconciliationOut,
    StoreOut,
    SupplierOut,
    SupplierProductTermOut,
)

router = APIRouter(tags=["masters"])


@router.get("/stores", response_model=list[StoreOut])
def list_stores(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> list[StoreOut]:
    rows = db.execute(select(Store).where(Store.organisation_id == principal.organisation_id)).scalars().all()
    return [StoreOut.model_validate(r) for r in rows]


@router.get("/suppliers", response_model=list[SupplierOut])
def list_suppliers(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> list[SupplierOut]:
    rows = db.execute(select(Supplier).where(Supplier.organisation_id == principal.organisation_id)).scalars().all()
    return [SupplierOut.model_validate(r) for r in rows]


@router.get("/supplier-product-terms", response_model=list[SupplierProductTermOut])
def list_supplier_product_terms(
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)
) -> list[SupplierProductTermOut]:
    rows = db.execute(
        select(SupplierProductTerm).where(SupplierProductTerm.organisation_id == principal.organisation_id)
    ).scalars().all()
    return [SupplierProductTermOut.model_validate(r) for r in rows]


@router.get("/business-settings", response_model=list[BusinessSettingVersionOut])
def list_business_settings(
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)
) -> list[BusinessSettingVersionOut]:
    rows = db.execute(
        select(BusinessSettingVersion).where(BusinessSettingVersion.organisation_id == principal.organisation_id)
    ).scalars().all()
    return [BusinessSettingVersionOut.model_validate(r) for r in rows]


@router.get("/stock-lots", response_model=list[StockLotOut])
def list_stock_lots(principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)) -> list[StockLotOut]:
    rows = db.execute(select(StockLot).where(StockLot.organisation_id == principal.organisation_id)).scalars().all()
    return [StockLotOut.model_validate(r) for r in rows]


@router.get("/stock-reconciliations", response_model=list[StockReconciliationOut])
def list_stock_reconciliations(
    principal: Principal = Depends(get_current_principal), db: Session = Depends(get_db)
) -> list[StockReconciliationOut]:
    rows = db.execute(
        select(StockReconciliation).where(StockReconciliation.organisation_id == principal.organisation_id)
    ).scalars().all()
    return [StockReconciliationOut.model_validate(r) for r in rows]
