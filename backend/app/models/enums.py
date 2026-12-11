"""Canonical enumerations.

The nine canonical status domains below are copied verbatim from Step 2 (PRD) / Step 5
(architecture) / Step 6 (data contracts) and MUST NOT be extended with new words — that
rule is restated at every project gate. Everything else in this file (Role, MovementType,
Track, etc.) is ordinary schema vocabulary this build introduces to implement the agreed
entity catalogue; it is not itself "business data".
"""
from __future__ import annotations

import enum


class ImportProcessingStatus(str, enum.Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ImportQualityStatus(str, enum.Enum):
    NOT_ASSESSED = "not_assessed"
    ACCEPTED = "accepted"
    ACCEPTED_WITH_EXCLUSIONS = "accepted_with_exclusions"
    REJECTED = "rejected"


class StockReconciliationStatus(str, enum.Enum):
    UNRECONCILED = "unreconciled"
    RECONCILED = "reconciled"
    EXCEPTION = "exception"


class ModelEligibilityStatus(str, enum.Enum):
    NOT_ASSESSED = "not_assessed"
    ELIGIBLE = "eligible"
    INELIGIBLE = "ineligible"


class ForecastValidityStatus(str, enum.Enum):
    NOT_GENERATED = "not_generated"
    VALID = "valid"
    BLOCKED = "blocked"
    STALE = "stale"
    FAILED = "failed"


class RecommendationReviewStatus(str, enum.Enum):
    BLOCKED = "blocked"
    AWAITING_REVIEW = "awaiting_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    STALE = "stale"


class OrderExportStatus(str, enum.Enum):
    NOT_EXPORTED = "not_exported"
    EXPORTED = "exported"
    SUPERSEDED = "superseded"


class ExternalSubmissionStatus(str, enum.Enum):
    NOT_RECORDED = "not_recorded"
    EXTERNALLY_SUBMITTED = "externally_submitted"
    ACKNOWLEDGED = "acknowledged"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class ReceivingStatus(str, enum.Enum):
    NOT_EXPECTED = "not_expected"
    AWAITING_RECEIPT = "awaiting_receipt"
    PARTIALLY_RECEIVED = "partially_received"
    RECEIVED = "received"
    CLOSED_SHORT = "closed_short"


# --- Supporting vocabulary (schema design for this build; not a canonical-status domain) ---


class RoleCode(str, enum.Enum):
    BUYER = "buyer"
    MANAGER = "manager"
    DATA_SCIENTIST = "data_scientist"
    ADMIN = "admin"
    RECEIVING_CLERK = "receiving_clerk"


class RetrievalStatus(str, enum.Enum):
    NOT_RETRIEVED = "not_retrieved"
    RETRIEVED = "retrieved"
    RETRIEVAL_FAILED = "retrieval_failed"


class ObservationGrain(str, enum.Enum):
    DAILY = "daily"
    HOURLY = "hourly"


class ExperimentTrack(str, enum.Enum):
    S = "S"  # observed_sales, censored stockout sales retained
    A = "A"  # available_period_demand_proxy, fully-in-stock windows only


class MovementType(str, enum.Enum):
    RECEIPT = "receipt"
    SALE = "sale"
    WASTE = "waste"
    SUPPLIER_RETURN = "supplier_return"
    CUSTOMER_RETURN = "customer_return"
    TRANSFER_IN = "transfer_in"
    TRANSFER_OUT = "transfer_out"
    ADJUSTMENT = "adjustment"


class ApprovalDecision(str, enum.Enum):
    APPROVED = "approved"
    REJECTED = "rejected"


class AuditDecision(str, enum.Enum):
    ALLOWED = "allowed"
    DENIED = "denied"
