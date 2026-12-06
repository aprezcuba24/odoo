# Part of Odoo. See LICENSE file for full copyright and licensing details.

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class CheckoutLineIn(BaseModel):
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


class CheckoutCreateBody(BaseModel):
    model_config = ConfigDict(extra='forbid')

    client_checkout_id: str = Field(..., min_length=1, max_length=64)
    lines: list[CheckoutLineIn] = Field(..., min_length=1)
    order_bridge_order_id: int | None = Field(default=None, gt=0)
    payment_method: Literal['offline', 'gateway'] = Field(
        default='offline',
        description='Modo de pago: offline (sin pasarela, una moneda por llamada) o gateway (conversión a moneda de cobro).',
    )
    client_purchase_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
        description='Identificador compartido con el pedido de tienda (obligatorio si payment_method es gateway).',
    )
    include_messaging_fee: bool = Field(
        default=True,
        description='Si es false, no congela tarifa de mensajería en las subórdenes de este checkout (útil para partes adicionales del mismo comerciante en otra moneda).',
    )
    digital_payment: bool = Field(
        default=False,
        description=(
            'Si es true, el cliente pagará por una vía digital de forma manual '
            '(sin pasarela). Si se omite, se asume false. Se aplica a todas las '
            'subórdenes de este checkout.'
        ),
    )

    @field_validator('client_checkout_id')
    @classmethod
    def client_checkout_id_not_blank(cls, v: str) -> str:
        s = str(v).strip()
        if not s:
            raise ValueError('client_checkout_id no puede estar vacío')
        return s

    @field_validator('client_purchase_id')
    @classmethod
    def client_purchase_id_not_blank(cls, v: str | None) -> str | None:
        if v is None:
            return v
        s = str(v).strip()
        if not s:
            raise ValueError('client_purchase_id no puede estar vacío')
        return s

    @field_validator('digital_payment', mode='before')
    @classmethod
    def digital_payment_null_as_false(cls, v: Any) -> bool:
        if v is None:
            return False
        return v

    @model_validator(mode='after')
    def check_gateway_purchase_id(self) -> CheckoutCreateBody:
        if self.payment_method == 'gateway' and not self.client_purchase_id:
            raise ValueError(
                'client_purchase_id es obligatorio cuando payment_method es gateway'
            )
        return self
