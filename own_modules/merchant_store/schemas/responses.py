# Part of Odoo. See LICENSE file for full copyright and licensing details.

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from odoo.addons.order_bridge.schemas.responses import (
    DeliveryAddressOut,
    ProductAttributeOut,
    ProductVariantOut,
    SaleOrderSummary,
)
from odoo.addons.order_bridge.utils.constant import DEFAULT_STORE_STATE, STORE_STATE_VALID


def _odoo_falsy_str(v: Any) -> str | None:
    if v is None or v is False:
        return None
    return str(v) if v is not None else None


class MerchantRow(BaseModel):
    model_config = ConfigDict(extra='forbid')

    id: int
    name: str
    description: str | None = None
    logo_url: str | None = None
    logo_thumbnail_url: str | None = None

    @field_validator('description', mode='before')
    @classmethod
    def description_falsy(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class MerchantsListResponse(BaseModel):
    model_config = ConfigDict(extra='forbid')

    items: list[MerchantRow]
    total: int


class MerchantMessagingPriceRow(BaseModel):
    model_config = ConfigDict(extra='forbid')

    merchant_id: int
    amount: float
    negotiable: bool = False
    currency: str | None = None

    @field_validator('currency', mode='before')
    @classmethod
    def currency_falsy(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class MerchantMessagingPricesResponse(BaseModel):
    model_config = ConfigDict(extra='forbid')

    neighborhood_id: int
    currency: str | None = None
    items: list[MerchantMessagingPriceRow]

    @field_validator('currency', mode='before')
    @classmethod
    def currency_falsy(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class MerchantMessagingPriceResponse(BaseModel):
    model_config = ConfigDict(extra='forbid')

    merchant_id: int
    neighborhood_id: int
    amount: float
    negotiable: bool = False
    currency: str | None = None

    @field_validator('currency', mode='before')
    @classmethod
    def currency_falsy(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class MerchantProductListRow(BaseModel):
    model_config = ConfigDict(extra='forbid')

    id: int
    name: str
    list_price: float
    currency: str | None = None
    merchant_id: int
    uom_name: str | None = None
    image_url: str | None = None
    image_thumbnail_url: str | None = None
    has_variants: bool = False
    attributes: list[ProductAttributeOut] = Field(default_factory=list)
    variants: list[ProductVariantOut] = Field(default_factory=list)

    @field_validator('uom_name', 'currency', mode='before')
    @classmethod
    def uom_falsy(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class MerchantProductDetailResponse(MerchantProductListRow):
    model_config = ConfigDict(extra='forbid')

    description_sale: str | None = None

    @field_validator('description_sale', mode='before')
    @classmethod
    def desc_falsy(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)


class MerchantProductsPageResponse(BaseModel):
    model_config = ConfigDict(extra='forbid')

    items: list[MerchantProductListRow]
    limit: int
    offset: int
    total: int


class MerchantOrderLineOut(BaseModel):
    model_config = ConfigDict(extra='forbid')

    product_id: int
    name: str
    qty: float
    price_unit: float
    price_subtotal: float
    image_url: str | None = None
    image_thumbnail_url: str | None = None


class MerchantOrderSummary(BaseModel):
    model_config = ConfigDict(extra='forbid')

    id: int
    name: str
    merchant_id: int
    merchant_name: str
    client_checkout_id: str | None = None
    order_bridge_order_id: int | None = None
    state: str
    store_state: STORE_STATE_VALID
    date_order: str | None = None
    amount_total: float
    messaging_fee: float = 0.0
    messaging_fee_negotiable: bool = False
    currency: str | None = None
    delivery_address: DeliveryAddressOut | None = None
    digital_payment: bool = False

    @field_validator('client_checkout_id', 'currency', mode='before')
    @classmethod
    def falsy_to_none(cls, v: Any) -> str | None:
        return _odoo_falsy_str(v)

    @field_validator('order_bridge_order_id', mode='before')
    @classmethod
    def falsy_id(cls, v: Any) -> int | None:
        if v is None or v is False:
            return None
        return int(v)

    @field_validator('store_state', mode='before')
    @classmethod
    def store_state_str(cls, v: Any) -> str:
        return str(v) if v is not None else DEFAULT_STORE_STATE


class MerchantOrderDetailResponse(MerchantOrderSummary):
    model_config = ConfigDict(extra='forbid')

    lines: list[MerchantOrderLineOut]


class MerchantOrdersPageResponse(BaseModel):
    model_config = ConfigDict(extra='forbid')

    items: list[MerchantOrderSummary]
    limit: int
    offset: int
    total: int


class CheckoutCreatedResponse(BaseModel):
    model_config = ConfigDict(extra='forbid')

    client_checkout_id: str
    orders: list[MerchantOrderDetailResponse]


class StorePurchaseItem(BaseModel):
    model_config = ConfigDict(extra='forbid')

    source: Literal['store'] = 'store'
    order: SaleOrderSummary


class MerchantPurchaseItem(BaseModel):
    model_config = ConfigDict(extra='forbid')

    source: Literal['merchant'] = 'merchant'
    order: MerchantOrderSummary


PurchaseItem = Annotated[
    StorePurchaseItem | MerchantPurchaseItem,
    Field(discriminator='source'),
]


class MerchantPurchasesPageResponse(BaseModel):
    model_config = ConfigDict(extra='forbid')

    items: list[PurchaseItem]
    limit: int
    offset: int
    total: int


class SimpleErrorResponse(BaseModel):
    model_config = ConfigDict(extra='forbid')

    error: str


class MessageErrorResponse(BaseModel):
    model_config = ConfigDict(extra='forbid')

    error: str
    message: str
