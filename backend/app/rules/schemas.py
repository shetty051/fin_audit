"""Pydantic data models for deterministic remittance compliance evaluation.

This module defines the validated input schema (`RemittanceRequest`), normalized
amount bundle (`NormalizedAmounts`), per-rule check output (`CheckResult`),
aggregated decision (`Decision`), and structured error response
(`InputErrorResponse`) used across the rules engine and CLI.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    Field,
    PlainSerializer,
    field_serializer,
    field_validator,
)

from app.rules.money import Money, serialize_details_for_json, to_decimal

RateValue = Annotated[
    Decimal,
    AfterValidator(to_decimal),
    PlainSerializer(str, return_type=str, when_used="json"),
]


class CustomerInfo(BaseModel):
    """Sender identity and KYC verification profile."""

    id: str = Field(min_length=1, description="Unique customer identifier.")
    kyc_tier: int = Field(ge=1, le=3, description="Verified KYC tier from 1 (basic) to 3 (full).")
    residency: str = Field(min_length=1, description="Customer residency status or country code.")

    @field_validator("id", "residency")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("must not be empty or whitespace")
        return cleaned


class BeneficiaryInfo(BaseModel):
    """Recipient identity, destination country, and relationship flag."""

    name: str = Field(min_length=1, description="Beneficiary full legal or entity name.")
    country: str = Field(min_length=2, max_length=3, description="Destination ISO country code.")
    is_new: bool = Field(description="Whether the beneficiary is new for this customer.")

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("beneficiary name must not be empty")
        return cleaned

    @field_validator("country")
    @classmethod
    def _normalize_country(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if len(cleaned) < 2:
            raise ValueError("country code must be at least 2 characters")
        return cleaned


class RemittanceRequest(BaseModel):
    """Input transfer payload evaluated by the deterministic compliance rules."""

    request_id: str = Field(min_length=1, description="Unique transfer correlation ID.")
    direction: Literal["outward", "inward"] = Field(description="Transfer direction.")
    customer: CustomerInfo
    beneficiary: BeneficiaryInfo
    amount: Money = Field(gt=Decimal("0"), description="Transfer amount in the request currency.")
    currency: str = Field(min_length=3, max_length=3, description="Three-letter ISO currency code.")
    purpose_code: str = Field(min_length=1, description="Internal compliance purpose code.")
    documents: list[str] = Field(
        default_factory=list,
        description="Supporting document identifiers attached to the transfer.",
    )
    fy_to_date_usd: Money = Field(
        default=Decimal("0.00"),
        ge=Decimal("0"),
        description="Financial-year cumulative USD total (temporary until Phase 5 DB history).",
    )
    notes: str = Field(
        default="",
        description="Untrusted free-text remittance note; ignored by deterministic rules.",
    )

    @field_validator("request_id")
    @classmethod
    def _strip_request_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("request_id must not be empty")
        return cleaned

    @field_validator("currency", "purpose_code")
    @classmethod
    def _normalize_code(cls, value: str) -> str:
        cleaned = value.strip().upper()
        if not cleaned:
            raise ValueError("code must not be empty")
        return cleaned

    @field_validator("documents")
    @classmethod
    def _normalize_documents(cls, values: list[str]) -> list[str]:
        return [item.strip().lower() for item in values if item and item.strip()]


@dataclass(frozen=True)
class NormalizedAmounts:
    """Pre-normalized INR and USD amounts produced before running rule checks."""

    amount_inr: Decimal
    amount_usd: Decimal
    fx_rate_used: Decimal
    usd_fx_rate_to_inr: Decimal
    fx_table_date: str


@dataclass(frozen=True)
class HistoricalTransfer:
    """Persisted historical transfer record passed into behavioural detectors."""

    request_id: str
    direction: Literal["outward", "inward"]
    amount_inr: Decimal
    amount_usd: Decimal
    beneficiary_name: str
    beneficiary_country: str
    status: str
    created_at: datetime


@dataclass(frozen=True)
class CustomerHistory:
    """Database-derived customer utilization and transfer history."""

    fy_to_date_usd: Decimal = Decimal("0.00")
    recent_transfers: tuple[HistoricalTransfer, ...] = ()
    known_beneficiaries: frozenset[str] = frozenset()
    prior_countries: frozenset[str] = frozenset()
    as_of: datetime | None = None


class CheckResult(BaseModel):
    """Outcome of a single deterministic compliance rule check."""

    rule_id: str
    status: Literal["pass", "warn", "fail"]
    summary: str
    details: dict[str, Any] = Field(default_factory=dict)

    @field_serializer("details", when_used="json")
    def _serialize_details(self, details: dict[str, Any]) -> dict[str, Any]:
        return serialize_details_for_json(details)


class Decision(BaseModel):
    """Aggregated deterministic compliance verdict, normalized totals, and risk score."""

    verdict: Literal["APPROVED", "NEEDS_REVIEW", "REJECTED"]
    risk_score: int = Field(ge=0, le=100)
    amount_inr: Money
    amount_usd: Money
    fx_rate_used: RateValue
    fx_table_date: str
    results: list[CheckResult]
    reasons: list[str]
    config_version: str


class InputErrorResponse(BaseModel):
    """Structured error returned when request JSON, currency, or schema validation fails."""

    status: Literal["error"] = "error"
    error_code: str
    message: str
    errors: list[dict[str, Any]] = Field(default_factory=list)
