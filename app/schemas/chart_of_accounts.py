
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


AccountType = Literal[
    "asset",
    "liability",
    "equity",
    "revenue",
    "expense",
]

CashFlowCategory = Literal[
    "operating",
    "investing",
    "financing",
]


class AccountCreate(BaseModel):
    code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=200)
    account_type: AccountType
    is_cash_equivalent: bool = False
    cash_flow_category: CashFlowCategory | None = None
    description: str | None = Field(default=None, max_length=5000)

    @field_validator("code", "name")
    @classmethod
    def validate_required_text(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value

    @field_validator("account_type", mode="before")
    @classmethod
    def normalize_account_type(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("cash_flow_category", mode="before")
    @classmethod
    def normalize_cash_flow_category(cls, value):
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("description")
    @classmethod
    def clean_description(cls, value):
        return value.strip() or None if value is not None else None


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organization_id: UUID
    code: str
    name: str
    account_type: str
    is_active: bool
    is_cash_equivalent: bool
    cash_flow_category: str | None
    description: str | None
