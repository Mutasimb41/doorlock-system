from sqlalchemy.orm import Session
from datetime import datetime
from typing import Optional

from models import Person, Credential, Door, AccessEvent


def create_person(db: Session, name: str, type_: str, code: str, status: str):
    p = Person(name=name, type=type_, code=code, status=status)
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def list_persons(db: Session, limit: int = 200):
    return db.query(Person).order_by(Person.id.desc()).limit(limit).all()


def assign_credential(db: Session, person_id: int, card_uid: str, type_: str, status: str):
    c = Credential(person_id=person_id, card_uid=card_uid, type=type_, status=status)
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


def list_doors(db: Session):
    return db.query(Door).order_by(Door.id.asc()).all()


def find_credential_active(db: Session, card_uid: str):
    return db.query(Credential).filter(
        Credential.card_uid == card_uid,
        Credential.status == "ACTIVE"
    ).first()


def save_event(
    db: Session,
    event_time: datetime,
    door_id: int,
    card_uid: str,
    person_id: Optional[int],
    result: str,
    direction: str,
    raw_payload: Optional[str],
):
    ev = AccessEvent(
        event_time=event_time,
        door_id=door_id,
        card_uid=card_uid,
        person_id=person_id,
        result=result,
        direction=direction,
        raw_payload=raw_payload,
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return ev


def list_events(
    db: Session,
    limit: int = 50,
    door_id: Optional[int] = None,
    person_id: Optional[int] = None,
    card_uid: Optional[str] = None,
    start: Optional[datetime] = None,
    end: Optional[datetime] = None,
):
    q = db.query(AccessEvent)

    if door_id is not None:
        q = q.filter(AccessEvent.door_id == door_id)
    if person_id is not None:
        q = q.filter(AccessEvent.person_id == person_id)
    if card_uid is not None:
        q = q.filter(AccessEvent.card_uid == card_uid)
    if start is not None:
        q = q.filter(AccessEvent.event_time >= start)
    if end is not None:
        q = q.filter(AccessEvent.event_time <= end)

    return q.order_by(AccessEvent.event_time.desc()).limit(limit).all()
