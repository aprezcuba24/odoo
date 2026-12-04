# Part of Odoo. See LICENSE file for full copyright and licensing details.

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator

from odoo.addons.order_bridge.utils.fcm_topic import (
    validate_fcm_topic_string as _valid_fcm_topic,
)
from odoo.addons.order_bridge.utils.phone_match import canonical_registration_phone


class RegisterBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    device_key: str = Field(..., min_length=1)
    phone: str | None = Field(
        default=None,
        description=(
            'Teléfono en formato ``+5353024637`` (``+`` y dígitos, sin espacios). '
            'La app antigua puede enviar solo 8 dígitos; se guarda como ``+53`` más esos dígitos.'
        ),
    )
    device_info: str | None = None
    company_slug: str | None = Field(
        default=None,
        description=(
            'Slug público de la compañía (opcional si se envía X-Company-Slug, '
            'subdominio, hay una sola compañía, o el despliegue es single-tenant).'
        ),
    )

    @field_validator('phone')
    @classmethod
    def phone_canonical(cls, v: str | None) -> str | None:
        if v is None:
            return None
        canonical = canonical_registration_phone(v)
        if not canonical:
            raise ValueError(
                'El teléfono debe tener 8 dígitos o el formato +5353024637'
            )
        return canonical

    @field_validator('company_slug')
    @classmethod
    def company_slug_normalized(cls, v: str | None) -> str | None:
        if v is None:
            return None
        s = str(v).strip().lower()
        return s or None


class AddressFull(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

    street: str = Field(..., min_length=1)
    municipality_id: int = Field(..., gt=0)
    neighborhood_id: int = Field(..., gt=0)
    state: str = Field(..., min_length=1)


class ProfilePutBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

    name: str = Field(..., min_length=1)
    address: AddressFull


class AddressPatch(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

    street: str | None = None
    municipality_id: int | None = Field(
        default=None,
        description='Tras el merge con la dirección guardada, municipio y barrio deben quedar definidos.',
    )
    neighborhood_id: int | None = Field(
        default=None,
        description='Tras el merge con la dirección guardada, municipio y barrio deben quedar definidos.',
    )
    state: str | None = None

    @field_validator('municipality_id', 'neighborhood_id')
    @classmethod
    def positive_id_if_set(cls, v: int | None) -> int | None:
        if v is None:
            return v
        if v < 1:
            raise ValueError('el id debe ser mayor que cero')
        return v


class ProfilePatchBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

    name: str | None = None
    address: AddressPatch | None = None

    @field_validator('name')
    @classmethod
    def name_not_empty_if_present(cls, v: str | None) -> str | None:
        if v is None:
            return v
        s = str(v).strip()
        if not s:
            raise ValueError('el nombre no puede estar vacío')
        return s


class OrderLineIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

    product_id: int = Field(gt=0)
    qty: float = Field(gt=0)

    @model_validator(mode='before')
    @classmethod
    def pick_qty(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        q = data.get('qty')
        if q is None:
            q = data.get('product_uom_qty')
        out = {k: v for k, v in data.items() if k not in ('qty', 'product_uom_qty')}
        out['qty'] = q
        return out


class OrderCreateBody(BaseModel):
    model_config = ConfigDict(extra='forbid')

    client_order_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description=(
            'Clave de idempotencia generada por la app (p. ej. UUID v4). '
            'Reutilizar el mismo valor en reintentos del mismo checkout.'
        ),
    )
    lines: list[OrderLineIn] = Field(..., min_length=1)
    promo_code: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description='Código promocional o cupón (opcional).',
    )
    payment_method: Literal['offline', 'gateway'] = Field(
        default='offline',
        description='Modo de pago: offline (sin pasarela, una moneda por llamada) o gateway (conversión a moneda de cobro).',
    )
    client_purchase_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description='Identificador compartido entre pedido de tienda y subórdenes de comercios (obligatorio si payment_method es gateway).',
    )
    digital_payment: bool = Field(
        default=False,
        description=(
            'Si es true, el cliente pagará por una vía digital de forma manual '
            '(sin pasarela). Si se omite, se asume false.'
        ),
    )

    @field_validator('promo_code', 'client_purchase_id')
    @classmethod
    def promo_code_not_blank(cls, v: str | None) -> str | None:
        if v is None:
            return v
        s = str(v).strip()
        if not s:
            raise ValueError('el campo no puede estar vacío')
        return s

    @field_validator('client_order_id')
    @classmethod
    def client_order_id_not_blank(cls, v: str | None) -> str | None:
        if v is None:
            return v
        s = str(v).strip()
        if not s:
            raise ValueError('client_order_id no puede estar vacío')
        return s

    @field_validator('digital_payment', mode='before')
    @classmethod
    def digital_payment_null_as_false(cls, v: Any) -> bool:
        if v is None:
            return False
        return v

    @model_validator(mode='after')
    def check_stock(self, info: ValidationInfo) -> OrderCreateBody:
        if self.payment_method == 'gateway' and not self.client_purchase_id:
            raise ValueError(
                'client_purchase_id es obligatorio cuando payment_method es gateway'
            )
        ctx = info.context
        if not ctx:
            return self
        env = ctx.get('env')
        catalog_company = ctx.get('catalog_company')
        product_domain = ctx.get('product_domain')
        if not env or not catalog_company or product_domain is None:
            return self
        # Deferred import so ``schemas`` can load in export_openapi without package parents.
        from odoo.addons.order_bridge.utils import order_stock

        order_stock.validate_order_lines_stock(env, catalog_company, product_domain, self.lines)
        return self


class PushTokenBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

    fcm_token: str = Field(...)
    platform: Literal['android', 'ios']
    subscribe_topics: list[str] = Field(default_factory=list)

    @field_validator('fcm_token')
    @classmethod
    def fcm_token_not_empty(cls, v: str) -> str:
        s = (v or '').strip()
        if not s:
            raise ValueError('El fcm_token no puede estar vacío')
        return s

    @field_validator('subscribe_topics')
    @classmethod
    def validate_subscribe_topics(cls, v: list[str]) -> list[str]:
        for t in v:
            _valid_fcm_topic(t)
        return v


class PushTopicsPatchBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

    subscribe_topics: list[str] = Field(default_factory=list)
    unsubscribe_topics: list[str] = Field(default_factory=list)

    @field_validator('subscribe_topics', 'unsubscribe_topics')
    @classmethod
    def validate_topic_strings(cls, v: list[str]) -> list[str]:
        for t in v:
            _valid_fcm_topic(t)
        return v
