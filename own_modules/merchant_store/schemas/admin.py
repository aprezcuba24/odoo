# Part of Odoo. See LICENSE file for full copyright and licensing details.

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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


class AdminUomsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[AdminUomRow]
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
