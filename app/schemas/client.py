from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, EmailStr, Field

class ClientBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    contact_person: str | None = Field(default=None, max_length=100)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    notes: str | None = None

class ClientCreate(ClientBase):
    status: Literal["active", "archived"] = "active"

class ClientUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    contact_person: str | None = Field(default=None, max_length=100)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    status: Literal["active", "archived"] | None = None
    notes: str | None = None

class ClientResponse(ClientBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str
    created_at: datetime


class ClientListResponse(BaseModel):
    items: list[ClientResponse]
    total: int
    skip: int
    limit: int