# Part of Odoo. See LICENSE file for full copyright and licensing details.

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from odoo.addons.order_bridge.utils.constant import (
    DEFAULT_STORE_STATE,
    STORE_STATE_VALID,
    STORE_STATE_VALID_CHOICES,
)

_STORE_STATE_KEYS = {key for key, _label in STORE_STATE_VALID_CHOICES}


def _params_to_dict(params: Any) -> dict[str, Any]:
    if hasattr(params, "to_dict"):
        raw = params.to_dict(flat=True)
    else:
        raw = dict(params)
    out: dict[str, Any] = {}
    for key, value in raw.items():
        if value is None or value == "":
            continue
        out[str(key)] = value
    return out


def _odoo_falsy_str(v: Any) -> str | None:
    if v is None or v is False:
        return None
    return str(v) if v is not None else None


class AdminLoginBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    login: str = Field(..., min_length=1, max_length=256)
    password: str = Field(..., min_length=1, max_length=256)


class AdminLoginResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_token: str
    token_type: Literal["Bearer"] = "Bearer"
    scope: Literal["merchant_store_admin"] = "merchant_store_admin"
    expires_at: datetime


class AdminMerchantRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    name: str
    active: bool


class AdminMerchantsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AdminMerchantRow]
    total: int


class AdminMerchantQuery(BaseModel):
    model_config = ConfigDict(extra="ignore")

    merchant_id: int | None = Field(default=None, gt=0)

    @classmethod
    def from_request_params(cls, params: Any) -> AdminMerchantQuery:
        return cls.model_validate(_params_to_dict(params))


class AdminProductsListQuery(AdminMerchantQuery):
    limit: int = Field(default=80, ge=1, le=200)
    offset: int = Field(default=0, ge=0)
    search: str | None = None

    @field_validator("search")
    @classmethod
    def strip_search(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        return s or None

    @classmethod
    def from_request_params(cls, params: Any) -> AdminProductsListQuery:
        return cls.model_validate(_params_to_dict(params))


class AdminProductCreateBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(..., min_length=1, max_length=256)
    merchant_id: int | None = Field(default=None, gt=0)
    description_sale: str | None = None
    uom_id: int | None = Field(default=None, gt=0)
    taxes_id: list[int] | None = None
    image_1920: str | None = None
    active: bool = True
    list_price: float | None = Field(default=None, ge=0)
    price_currency_id: int | None = Field(default=None, gt=0)

    @field_validator("taxes_id")
    @classmethod
    def taxes_positive(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return None
        if any(tax_id <= 0 for tax_id in v):
            msg = "taxes_id debe contener identificadores positivos"
            raise ValueError(msg)
        return v


class AdminProductPatchBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=256)
    merchant_id: int | None = Field(default=None, gt=0)
    description_sale: str | None = None
    uom_id: int | None = Field(default=None, gt=0)
    taxes_id: list[int] | None = None
    image_1920: str | None = None
    active: bool | None = None
    list_price: float | None = Field(default=None, ge=0)
    price_currency_id: int | None = Field(default=None, gt=0)

    @field_validator("taxes_id")
    @classmethod
    def taxes_positive(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return None
        if any(tax_id <= 0 for tax_id in v):
            msg = "taxes_id debe contener identificadores positivos"
            raise ValueError(msg)
        return v


class AdminTaxRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    name: str
    amount: float


class AdminUomRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    name: str


class AdminCurrencyRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    name: str
    symbol: str


class AdminUomsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AdminUomRow]
    total: int


class AdminCurrenciesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AdminCurrencyRow]
    total: int


class AdminTaxesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AdminTaxRow]
    total: int


class AdminProductResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    name: str
    merchant_id: int
    active: bool
    description_sale: str | None = None
    uom_id: int | None = None
    uom_name: str | None = None
    taxes: list[AdminTaxRow] = Field(default_factory=list)
    image_url: str | None = None
    image_thumbnail_url: str | None = None
    list_price: float
    price_currency_id: int | None = None
    currency: str | None = None

    @field_validator("description_sale", "uom_name", "currency", mode="before")
    @classmethod
    def falsy_str(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class AdminProductsPageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AdminProductResponse]
    limit: int
    offset: int
    total: int
    merchant_id: int


class AdminProductDeletedResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    deleted: bool = True


class AdminAttributeValueRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    name: str
    html_color: str | None = None

    @field_validator("html_color", mode="before")
    @classmethod
    def falsy_str(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class AdminProductTemplateAttributeValueRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    value_id: int
    name: str
    html_color: str | None = None
    price_extra: float

    @field_validator("html_color", mode="before")
    @classmethod
    def falsy_str(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class AdminAttributeRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    name: str
    display_type: str
    values: list[AdminAttributeValueRow] = Field(default_factory=list)


class AdminAttributesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AdminAttributeRow]
    total: int


class AdminAttributeCreateBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(..., min_length=1, max_length=256)
    display_type: Literal["radio", "pills", "select", "color", "image"] = "radio"


class AdminAttributeValueCreateBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(..., min_length=1, max_length=256)
    html_color: str | None = Field(default=None, max_length=32)


class AdminProductAttributeLineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attribute_id: int = Field(..., gt=0)
    value_ids: list[int] = Field(..., min_length=1)

    @field_validator("value_ids")
    @classmethod
    def values_positive(cls, v: list[int]) -> list[int]:
        if any(value_id <= 0 for value_id in v):
            msg = "value_ids debe contener identificadores positivos"
            raise ValueError(msg)
        if len(v) != len(set(v)):
            msg = "value_ids no puede repetir identificadores"
            raise ValueError(msg)
        return v


class AdminProductAttributesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attribute_lines: list[AdminProductAttributeLineIn] = Field(default_factory=list)

    @field_validator("attribute_lines")
    @classmethod
    def unique_attributes(
        cls,
        v: list[AdminProductAttributeLineIn],
    ) -> list[AdminProductAttributeLineIn]:
        attribute_ids = [line.attribute_id for line in v]
        if len(attribute_ids) != len(set(attribute_ids)):
            msg = "attribute_lines no puede repetir el mismo atributo"
            raise ValueError(msg)
        return v


class AdminProductAttributeLineOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    attribute_id: int
    attribute_name: str
    value_ids: list[int]
    values: list[AdminProductTemplateAttributeValueRow] = Field(default_factory=list)


class AdminVariantAttributeValueRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attribute_id: int
    attribute_name: str
    value_id: int
    value_name: str


class AdminVariantResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    product_tmpl_id: int
    name: str
    active: bool
    attribute_values: list[AdminVariantAttributeValueRow] = Field(default_factory=list)
    lst_price: float
    price_extra: float
    currency: str | None = None
    image_url: str | None = None
    image_thumbnail_url: str | None = None

    @field_validator("currency", mode="before")
    @classmethod
    def falsy_str(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class AdminVariantsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AdminVariantResponse]
    total: int
    merchant_id: int
    product_tmpl_id: int


class AdminVariantPatchBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    image_variant_1920: str | None = None


class AdminProductAttributeValuePriceIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int = Field(..., gt=0)
    price_extra: float


class AdminProductAttributeValuesPatchBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attribute_values: list[AdminProductAttributeValuePriceIn] = Field(..., min_length=1)

    @field_validator("attribute_values")
    @classmethod
    def unique_ids(
        cls,
        v: list[AdminProductAttributeValuePriceIn],
    ) -> list[AdminProductAttributeValuePriceIn]:
        ids = [item.id for item in v]
        if len(ids) != len(set(ids)):
            msg = "attribute_values no puede repetir identificadores"
            raise ValueError(msg)
        return v


class AdminProductDetailResponse(AdminProductResponse):
    attribute_lines: list[AdminProductAttributeLineOut] = Field(default_factory=list)
    variants: list[AdminVariantResponse] = Field(default_factory=list)


class AdminOrdersListQuery(AdminMerchantQuery):
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)
    store_state: str | None = None

    @field_validator("store_state")
    @classmethod
    def validate_store_state(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = str(v).strip()
        if not s:
            return None
        if s not in _STORE_STATE_KEYS:
            msg = f"store_state inválido: {s}"
            raise ValueError(msg)
        return s

    @classmethod
    def from_request_params(cls, params: Any) -> AdminOrdersListQuery:
        return cls.model_validate(_params_to_dict(params))


class AdminOrderLineOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int
    name: str
    qty: float
    price_unit: float
    price_subtotal: float
    image_url: str | None = None
    image_thumbnail_url: str | None = None


class AdminOrderSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    name: str
    merchant_id: int
    merchant_name: str
    client_checkout_id: str | None = None
    order_bridge_order_id: int | None = None
    state: str
    store_state: STORE_STATE_VALID
    date_order: str | None = None
    amount_untaxed: float
    amount_tax: float
    amount_total: float
    messaging_fee: float = 0.0
    messaging_fee_negotiable: bool = False
    amount_total_with_messaging: float
    currency: str | None = None
    digital_payment: bool = False

    @field_validator("client_checkout_id", "currency", mode="before")
    @classmethod
    def falsy_to_none(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)

    @field_validator("order_bridge_order_id", mode="before")
    @classmethod
    def falsy_id(cls, v: Any) -> int | None:
        if v is None or v is False:
            return None
        return int(v)

    @field_validator("store_state", mode="before")
    @classmethod
    def store_state_str(cls, v: Any) -> str:
        return str(v) if v is not None else DEFAULT_STORE_STATE


class AdminOrderDetailResponse(AdminOrderSummary):
    lines: list[AdminOrderLineOut] = Field(default_factory=list)


class AdminOrdersPageResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AdminOrderSummary]
    limit: int
    offset: int
    total: int
    merchant_id: int


_DASHBOARD_MAX_RANGE_DAYS = 366


class AdminDashboardQuery(AdminMerchantQuery):
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def dates_together_and_range(self) -> AdminDashboardQuery:
        if (self.date_from is None) != (self.date_to is None):
            msg = "date_from y date_to deben enviarse juntos"
            raise ValueError(msg)
        if self.date_from is None or self.date_to is None:
            return self
        if self.date_from > self.date_to:
            msg = "date_from no puede ser posterior a date_to"
            raise ValueError(msg)
        if (self.date_to - self.date_from).days + 1 > _DASHBOARD_MAX_RANGE_DAYS:
            msg = "el rango no puede superar 366 días"
            raise ValueError(msg)
        return self

    @classmethod
    def from_request_params(cls, params: Any) -> AdminDashboardQuery:
        return cls.model_validate(_params_to_dict(params))


class AdminDashboardProducts(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    active: int
    inactive: int


class AdminDashboardOrdersByState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reviewing: int = 0
    negotiating: int = 0
    ready_for_delivery: int = 0
    delivered: int = 0
    canceled: int = 0


class AdminDashboardRevenueRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str | None = None
    amount: float
    order_count: int
    average_ticket: float

    @field_validator("currency", mode="before")
    @classmethod
    def falsy_to_none(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class AdminDashboardRevenueChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str | None = None
    amount: float
    change_pct: float | None = None

    @field_validator("currency", mode="before")
    @classmethod
    def falsy_to_none(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class AdminDashboardComparison(BaseModel):
    model_config = ConfigDict(extra="forbid")

    previous_date_from: str
    previous_date_to: str
    order_count: int
    order_count_change_pct: float | None = None
    revenue: list[AdminDashboardRevenueChange] = Field(default_factory=list)


class AdminDashboardTopProductAmount(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str | None = None
    amount: float

    @field_validator("currency", mode="before")
    @classmethod
    def falsy_to_none(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class AdminDashboardTopProduct(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int
    name: str
    qty: float
    amounts: list[AdminDashboardTopProductAmount] = Field(default_factory=list)


class AdminDashboardResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    merchant_id: int
    timezone: str
    date_from: str
    date_to: str
    products: AdminDashboardProducts
    orders_by_state: AdminDashboardOrdersByState
    order_count: int
    pending_now: int
    revenue: list[AdminDashboardRevenueRow] = Field(default_factory=list)
    comparison: AdminDashboardComparison
    top_products: list[AdminDashboardTopProduct] = Field(default_factory=list)


class AdminDashboardDayRevenue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    currency: str | None = None
    amount: float

    @field_validator("currency", mode="before")
    @classmethod
    def falsy_to_none(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class AdminDashboardTimeseriesPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str
    order_count: int
    revenue: list[AdminDashboardDayRevenue] = Field(default_factory=list)


class AdminDashboardTimeseriesResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    merchant_id: int
    timezone: str
    date_from: str
    date_to: str
    points: list[AdminDashboardTimeseriesPoint] = Field(default_factory=list)
