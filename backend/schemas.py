from pydantic import BaseModel
from datetime import datetime
from typing import Optional


class PersonCreate(BaseModel):
    name: str
    type: str   # "student" or "staff"
    code: str
    status: str = "ACTIVE"


class CredentialCreate(BaseModel):
    person_id: int
    card_uid: str
    type: str = "CARD"
    status: str = "ACTIVE"


class DeviceEventIn(BaseModel):
    event_time: datetime
    door_id: int
    card_uid: str

    # allow the backend to compute the truth
    result: Optional[str] = None
    direction: str = "UNKNOWN"
    raw_payload: Optional[str] = None
