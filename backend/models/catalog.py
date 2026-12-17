"""Catalog validation: CSV row -> validated Product + ProductSource records.

Rules follow docs/architecture/database-design.md and docs/data-sources.md:
  * a retailer price is a *reference price*, never a TechCare price;
  * a missing price is None, never 0;
  * currency is only set when confirmed; unconfirmed prices stay currency-less;
  * CSV `not_applicable` currency status is mapped deliberately to DB `not_listed`.
"""
from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    ValidationError,
    field_validator,
    model_validator,
)


class Category(str, Enum):
    LAPTOP = "laptop"
    SMARTPHONE = "smartphone"
    TABLET = "tablet"
    ACCESSORY = "accessory"


class VerificationStatus(str, Enum):
    CANDIDATE = "candidate"
    VERIFIED = "verified"
    REJECTED = "rejected"


class CurrencyStatus(str, Enum):
    CONFIRMED = "confirmed"
    UNCONFIRMED = "unconfirmed"
    NOT_LISTED = "not_listed"


class Currency(str, Enum):
    ILS = "ILS"
    USD = "USD"
    JOD = "JOD"


CATEGORY_PREFIX = {
    Category.LAPTOP: "LAP",
    Category.SMARTPHONE: "PHN",
    Category.TABLET: "TAB",
    Category.ACCESSORY: "ACC",
}

# Retailers documented in docs/data-sources.md section 3.1.
RETAILER_HOSTS = frozenset(
    {"bluetech.ps", "cobrashop.ps", "officeone.ps", "atoz.ps", "ps.bcitechstore.com"}
)

CSV_COLUMNS = (
    "product_id", "model_group_id", "category", "brand", "model", "variant", "display_name",
    "cpu", "ram_gb", "storage_gb", "other_specs", "listed_price", "listed_currency",
    "listed_price_display", "currency_status", "retailer_name", "source_stock_label",
    "local_listing_url", "manufacturer_spec_url", "checked_on", "price_checked_on",
    "verification_status", "usage_notes", "reviewed_by",
)

_Num = StrictInt | StrictFloat  # bool is rejected by both


# ---------------------------------------------------------------------------
# Category-specific `other_specs`
# ---------------------------------------------------------------------------
class _Specs(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LaptopSpecs(_Specs):
    display_in: _Num | None = Field(default=None, gt=0, lt=30)
    display: str | None = Field(default=None, min_length=1, max_length=80)
    graphics: str | None = Field(default=None, min_length=1, max_length=80)
    gpu: str | None = Field(default=None, min_length=1, max_length=80)


class SmartphoneSpecs(_Specs):
    display_in: _Num | None = Field(default=None, gt=0, lt=12)


class TabletSpecs(_Specs):
    display_in: _Num | None = Field(default=None, gt=0, lt=20)
    connectivity: str | None = Field(default=None, min_length=1, max_length=80)


class AccessorySpecs(_Specs):
    connectivity: str | None = Field(default=None, min_length=1, max_length=80)
    dpi_max: StrictInt | None = Field(default=None, gt=0, le=100_000)
    chip: str | None = Field(default=None, min_length=1, max_length=80)
    charging_case: str | None = Field(default=None, min_length=1, max_length=80)
    anc: StrictBool | None = None


SPECS_BY_CATEGORY: dict[Category, type[_Specs]] = {
    Category.LAPTOP: LaptopSpecs,
    Category.SMARTPHONE: SmartphoneSpecs,
    Category.TABLET: TabletSpecs,
    Category.ACCESSORY: AccessorySpecs,
}


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", value)).strip()


def _https_url(value: str, *, field: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc or parsed.path in ("", "/"):
        raise ValueError(f"{field} must be an https URL with a path")
    return value


# ---------------------------------------------------------------------------
# DB-bound records
# ---------------------------------------------------------------------------
class ProductIn(BaseModel):
    """Row for `products`. `team_approved` is intentionally absent: import never approves."""

    model_config = ConfigDict(frozen=True)
    product_id: str
    model_group_id: str
    category: Category
    brand: str
    model: str
    variant: str
    display_name: str
    cpu: str | None
    ram_gb: int | None
    storage_gb: int | None
    other_specs: dict[str, Any]
    verification_status: VerificationStatus
    reviewed_by: str | None


class ProductSourceIn(BaseModel):
    """Row for `product_sources`: one dated retailer observation."""

    model_config = ConfigDict(frozen=True)
    product_id: str
    retailer_name: str
    listing_url: str
    reference_price: Decimal | None
    currency: Currency | None
    raw_price_display: str | None
    currency_status: CurrencyStatus
    observed_on: date
    listing_checked_on: date
    manufacturer_spec_url: str | None
    source_stock_label: str | None
    notes: str


# ---------------------------------------------------------------------------
# CSV row
# ---------------------------------------------------------------------------
class CatalogRow(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    product_id: str = Field(pattern=r"^(LAP|PHN|TAB|ACC)-\d{3}$")
    model_group_id: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9][a-z0-9-]*$")
    category: Category
    brand: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=160)
    variant: str = Field(min_length=1, max_length=255)
    display_name: str = Field(min_length=1, max_length=255)
    cpu: str | None = Field(default=None, max_length=120)
    ram_gb: int | None = Field(default=None, gt=0, le=4096)
    storage_gb: int | None = Field(default=None, gt=0, le=65_536)
    other_specs: dict[str, Any] = Field(default_factory=dict)
    listed_price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    listed_currency: Currency | None = None
    listed_price_display: str | None = Field(default=None, max_length=80)
    currency_status: CurrencyStatus
    retailer_name: str = Field(min_length=1, max_length=120)
    source_stock_label: str | None = Field(default=None, max_length=80)
    local_listing_url: str
    manufacturer_spec_url: str | None = None
    checked_on: date
    price_checked_on: date | None = None
    verification_status: VerificationStatus
    usage_notes: str = Field(min_length=1)
    reviewed_by: str | None = Field(default=None, max_length=120)

    # -- raw CSV preparation ------------------------------------------------
    @model_validator(mode="before")
    @classmethod
    def _prepare_csv_strings(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        out = {k: (v.strip() if isinstance(v, str) else v) for k, v in data.items()}
        out = {k: (None if v == "" else v) for k, v in out.items()}
        specs = out.get("other_specs")
        if isinstance(specs, str):
            try:
                out["other_specs"] = json.loads(specs)
            except json.JSONDecodeError as exc:
                raise ValueError(f"other_specs is not valid JSON: {exc.msg}") from exc
        elif specs is None:
            out["other_specs"] = {}
        # Deliberate mapping: CSV vocabulary `not_applicable` -> DB vocabulary `not_listed`.
        if out.get("currency_status") == "not_applicable":
            out["currency_status"] = CurrencyStatus.NOT_LISTED.value
        return out

    @field_validator("brand", "model", "variant", "display_name", "retailer_name")
    @classmethod
    def _normalize_text(cls, v: str) -> str:
        return _clean(v)

    @field_validator("listed_price", mode="before")
    @classmethod
    def _price_text(cls, v: Any) -> Any:
        if isinstance(v, float):
            raise ValueError("price must be given as an exact decimal string, not a float")
        if isinstance(v, str):
            try:
                return Decimal(v)
            except InvalidOperation as exc:
                raise ValueError(f"invalid price {v!r}") from exc
        return v

    @field_validator("local_listing_url")
    @classmethod
    def _listing_url(cls, v: str) -> str:
        _https_url(v, field="local_listing_url")
        host = (urlparse(v).hostname or "").casefold()
        host = host.removeprefix("www.")
        if host not in RETAILER_HOSTS:
            raise ValueError(f"listing host {host!r} is not a documented retailer {sorted(RETAILER_HOSTS)}")
        return v

    @field_validator("manufacturer_spec_url")
    @classmethod
    def _spec_url(cls, v: str | None) -> str | None:
        return None if v is None else _https_url(v, field="manufacturer_spec_url")

    @field_validator("checked_on", "price_checked_on")
    @classmethod
    def _not_future(cls, v: date | None) -> date | None:
        if v is not None and v > date.today():
            raise ValueError("date is in the future")
        return v

    # -- cross-field rules --------------------------------------------------
    @model_validator(mode="after")
    def _cross_checks(self) -> "CatalogRow":
        if not self.product_id.startswith(CATEGORY_PREFIX[self.category] + "-"):
            raise ValueError(
                f"product_id {self.product_id} does not match category {self.category.value}"
            )

        specs_model = SPECS_BY_CATEGORY[self.category]
        try:
            validated = specs_model.model_validate(self.other_specs)
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(map(str, e['loc'])) or 'other_specs'}: {e['msg']}" for e in exc.errors()
            )
            raise ValueError(f"other_specs invalid for {self.category.value}: {problems}") from exc
        self.other_specs = validated.model_dump(exclude_none=True)

        status, price = self.currency_status, self.listed_price
        if status is CurrencyStatus.CONFIRMED:
            if price is None or self.listed_currency is None:
                raise ValueError("confirmed currency requires both listed_price and listed_currency")
            if self.price_checked_on is None:
                raise ValueError("price_checked_on is required when a price is present")
        elif status is CurrencyStatus.UNCONFIRMED:
            if price is None:
                raise ValueError("unconfirmed currency still needs the observed listed_price")
            if self.listed_currency is not None:
                raise ValueError("listed_currency must stay blank while currency is unconfirmed")
            if self.price_checked_on is None:
                raise ValueError("price_checked_on is required when a price is present")
            if not self.listed_price_display:
                raise ValueError("unconfirmed price requires listed_price_display (raw symbol)")
            match = re.match(r"^\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(\S.*)$", self.listed_price_display)
            if not match or Decimal(match.group(1).replace(",", "")) != price:
                raise ValueError("listed_price_display must show the same amount plus its symbol")
        else:  # NOT_LISTED
            if any((price, self.listed_currency, self.listed_price_display, self.price_checked_on)):
                raise ValueError("not_applicable/not_listed rows must not carry price fields")

        if self.verification_status is VerificationStatus.VERIFIED:
            if price is None:
                raise ValueError("a verified product needs an individually listed price")
            if not self.manufacturer_spec_url:
                raise ValueError("a verified product needs a manufacturer_spec_url")
        return self

    # -- conversion to DB-bound records -------------------------------------
    def to_product(self) -> ProductIn:
        return ProductIn(
            product_id=self.product_id, model_group_id=self.model_group_id, category=self.category,
            brand=self.brand, model=self.model, variant=self.variant, display_name=self.display_name,
            cpu=self.cpu, ram_gb=self.ram_gb, storage_gb=self.storage_gb,
            other_specs=self.other_specs, verification_status=self.verification_status,
            reviewed_by=self.reviewed_by,
        )

    def to_source(self) -> ProductSourceIn:
        return ProductSourceIn(
            product_id=self.product_id, retailer_name=self.retailer_name,
            listing_url=self.local_listing_url, reference_price=self.listed_price,
            currency=self.listed_currency, raw_price_display=self.listed_price_display,
            currency_status=self.currency_status,
            observed_on=self.price_checked_on or self.checked_on,
            listing_checked_on=self.checked_on,
            manufacturer_spec_url=self.manufacturer_spec_url,
            source_stock_label=self.source_stock_label, notes=self.usage_notes,
        )


# ---------------------------------------------------------------------------
# File-level loading and validation
# ---------------------------------------------------------------------------
class CatalogValidationError(ValueError):
    """Raised with *all* problems found, so a bad CSV is fixed in one pass."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__(f"{len(errors)} catalog validation error(s):\n  - " + "\n  - ".join(errors))


def _identity(row: CatalogRow) -> tuple[str, str, str]:
    return (row.brand.casefold(), row.model.casefold(), row.variant.casefold())


def validate_rows(raw_rows: list[dict[str, str]], *, first_line: int = 2) -> list[CatalogRow]:
    errors: list[str] = []
    parsed: list[CatalogRow] = []
    for offset, raw in enumerate(raw_rows):
        line = first_line + offset
        label = raw.get("product_id") or "?"
        try:
            parsed.append(CatalogRow.model_validate(raw))
        except ValidationError as exc:
            for e in exc.errors():
                loc = ".".join(map(str, e["loc"])) or "row"
                errors.append(f"line {line} ({label}) {loc}: {e['msg']}")

    for name, keyfunc in (
        ("product_id", lambda r: r.product_id),
        ("(brand, model, variant)", _identity),
        ("local_listing_url", lambda r: (r.local_listing_url.casefold().rstrip("/"), r.retailer_name.casefold())),
    ):
        for key, n in Counter(keyfunc(r) for r in parsed).items():
            if n > 1:
                errors.append(f"duplicate {name}: {key!r} appears {n} times")
    if errors:
        raise CatalogValidationError(errors)
    return parsed


def load_catalog_csv(path: str | Path) -> list[CatalogRow]:
    """Read and validate a catalog CSV. Strict about the header; tolerant of a UTF-8 BOM."""
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        header = tuple(reader.fieldnames or ())
        if header != CSV_COLUMNS:
            missing = [c for c in CSV_COLUMNS if c not in header]
            extra = [c for c in header if c not in CSV_COLUMNS]
            raise CatalogValidationError(
                [f"header mismatch in {Path(path).name}: missing={missing} unexpected={extra}"
                 if (missing or extra) else f"header column order differs in {Path(path).name}"]
            )
        rows: list[dict[str, str]] = []
        for raw in reader:
            if None in raw:  # more cells than header columns
                raise CatalogValidationError([f"line {reader.line_num}: too many columns"])
            rows.append(raw)
    return validate_rows(rows)


def propose_demo_selling_price(row: CatalogRow) -> Decimal | None:
    """Propose the exact reference price from confirmed ILS evidence."""
    if (row.currency_status is not CurrencyStatus.CONFIRMED
            or row.listed_currency is not Currency.ILS
            or row.listed_price is None):
        return None
    return row.listed_price.quantize(Decimal("0.01"))
