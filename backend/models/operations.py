"""Validation for fictional operating data (demo stock, repair services/slots) and write payloads."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
import re
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from backend.models.catalog import Category


class SlotStatus(str, Enum):
    FREE = "free"
    BOOKED = "booked"
    BLOCKED = "blocked"


class TicketStatus(str, Enum):
    OPEN = "open"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"


class DemoPriceStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    UNAVAILABLE = "unavailable"


class DemoSellingPriceProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    product_id: str = Field(pattern=r"^(LAP|PHN|TAB|ACC)-\d{3}$")
    proposed_price_ils: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    based_on_source_id: int | None = Field(default=None, gt=0)
    status: DemoPriceStatus

    @model_validator(mode="after")
    def _proposal_state(self) -> "DemoSellingPriceProposal":
        if self.status is DemoPriceStatus.PENDING and (
            self.proposed_price_ils is None or self.based_on_source_id is None
        ):
            raise ValueError("a pending proposal needs an ILS price and source")
        if self.status is DemoPriceStatus.UNAVAILABLE and any(
            (self.proposed_price_ils, self.based_on_source_id)
        ):
            raise ValueError("an unavailable proposal cannot contain a price or source")
        if self.status in {DemoPriceStatus.APPROVED, DemoPriceStatus.REJECTED}:
            raise ValueError("imports cannot approve or reject demo prices")
        return self


_POLICY_ID = r"^TC-[A-Z]{2,5}-\d{2}$"


class DemoInventoryIn(BaseModel):
    """Fictional TechCare stock. Never derived from a retailer's stock label."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    product_id: str = Field(pattern=r"^(LAP|PHN|TAB|ACC)-\d{3}$")
    stock_qty: int = Field(ge=0, le=10_000)
    demo_only: bool = True

    @field_validator("demo_only")
    @classmethod
    def _always_demo(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError("demo inventory must be flagged demo_only")
        return v


class RepairServiceIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    service_name: str = Field(min_length=1, max_length=120)
    category: Category | None = None
    expected_duration_min: int = Field(gt=0, le=480)
    is_active: bool = True
    policy_source_id: str | None = Field(default=None, pattern=_POLICY_ID)


def _to_utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None:
        raise ValueError("timestamp must include a timezone (store UTC; convert for display only)")
    return value.astimezone(timezone.utc).replace(tzinfo=None)


class RepairSlotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    starts_at: datetime
    ends_at: datetime
    status: SlotStatus = SlotStatus.FREE

    _utc_starts = field_validator("starts_at")(_to_utc_naive)
    _utc_ends = field_validator("ends_at")(_to_utc_naive)

    @model_validator(mode="after")
    def _range(self) -> "RepairSlotIn":
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        if self.ends_at - self.starts_at > timedelta(hours=8):
            raise ValueError("a slot cannot be longer than 8 hours")
        return self


class RepairRequestCreate(BaseModel):
    """Write contract for the single booking tool (called only after explicit confirmation)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    session_id: UUID
    service_id: int = Field(gt=0)
    slot_id: int = Field(gt=0)
    product_id: str | None = Field(default=None, pattern=r"^(LAP|PHN|TAB|ACC)-\d{3}$")
    device_description: str | None = Field(default=None, min_length=1, max_length=255)
    issue_summary: str = Field(min_length=1, max_length=500)
    contact_reference: str | None = Field(default=None, max_length=120)
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9_-]{16,100}$")

    @model_validator(mode="after")
    def _device_known(self) -> "RepairRequestCreate":
        if self.product_id is None and self.device_description is None:
            raise ValueError("provide product_id or device_description")
        return self


class StaffTicketCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    session_id: UUID
    reason: str = Field(min_length=1, max_length=255)
    summary: str = Field(min_length=1, max_length=4000)
    status: TicketStatus = TicketStatus.OPEN


class SupportTicketForm(BaseModel):
    """Customer details reviewed before creating a staff ticket."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=60)
    contact: str = Field(min_length=5, max_length=120)
    issue: str = Field(min_length=3, max_length=2000)
    device_or_order: str | None = Field(default=None, max_length=120)

    @field_validator("contact")
    @classmethod
    def _contact(cls, value: str) -> str:
        phone = re.sub(r"[\s()+-]", "", value)
        if re.fullmatch(r"\d{8,15}", phone) or re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            return value
        raise ValueError("provide a phone number or email address")
