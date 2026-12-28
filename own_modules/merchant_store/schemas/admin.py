# Part of Odoo. See LICENSE file for full copyright and licensing details.

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AdminLoginBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra='forbid')

    login: str = Field(..., min_length=1, max_length=256)
    password: str = Field(..., min_length=1, max_length=256)


class AdminLoginResponse(BaseModel):
    model_config = ConfigDict(extra='forbid')

    access_token: str
    token_type: Literal['Bearer'] = 'Bearer'
    scope: Literal['merchant_store_admin'] = 'merchant_store_admin'
    expires_at: datetime
