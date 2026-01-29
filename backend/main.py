from fastapi import FastAPI, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional
from datetime import datetime

from db import get_db
from models import Person, Credential, Door, AccessEvent
from schemas import PersonCreate, CredentialCreate, DeviceEventIn

from starlette.middleware.sessions import SessionMiddleware
from auth import SESSION_SECRET
from dashboard import router as dashboard_router

app = FastAPI(title="NK Door Lock Access System")

# sessions for dashboard login
app.add_middleware(SessionMiddleware, secret_key=SESSION_SECRET)

# include dashboard routes (/login, /dashboard/..., etc.)
app.include_router(dashboard_router)


@app.get("/")
def root():
    return {"status": "ok", "message": "Door Lock API running"}


@app.get("/health")
def health():
    return {"status": "ok"}


# -------------------------
# Persons
# -------------------------
@app.post("/persons")
def create_person(payload: PersonCreate, db: Session = Depends(get_db)):
    if payload.type not in ("student", "staff"):
        raise HTTPException(status_code=400, detail="type must be student or staff")

    existing = db.query(Person).filter(Person.code == payload.code).first()
    if existing:
        raise HTTPException(status_code=400, detail="code already exists")

    p = Person(
        name=payload.name,
        type=payload.type,
        code=payload.code,
        status=payload.status
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


@app.get("/persons")
def list_persons(db: Session = Depends(get_db), limit: int = 200):
    return db.query(Person).order_by(Person.id.desc()).limit(limit).all()


# -------------------------
# Credentials
# -------------------------
@app.post("/credentials")
def assign_card(payload: CredentialCreate, db: Session = Depends(get_db)):
    person = db.query(Person).filter(Person.id == payload.person_id).first()
    if not person:
        raise HTTPException(status_code=404, detail="Person not found")

    existing = db.query(Credential).filter(Credential.card_uid == payload.card_uid).first()
    if existing:
        raise HTTPException(status_code=400, detail="card_uid already assigned")

    c = Credential(
        person_id=payload.person_id,
        card_uid=payload.card_uid.strip(),
        type=payload.type,
        status=payload.status
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


# -------------------------
# Doors
# -------------------------
@app.get("/doors")
def list_doors(db: Session = Depends(get_db)):
    return db.query(Door).order_by(Door.id.asc()).all()


# -------------------------
# Device Event Ingest  (EntryPass listener posts here)
# -------------------------
@app.post("/device/event")
def ingest_device_event(payload: DeviceEventIn, db: Session = Depends(get_db)):
    # door must exist
    door = db.query(Door).filter(Door.id == payload.door_id).first()
    if not door:
        raise HTTPException(status_code=404, detail="Door not found")

    # Find ACTIVE credential
    cred = db.query(Credential).filter(
        Credential.card_uid == payload.card_uid,
        Credential.status == "ACTIVE"
    ).first()

    person_id: Optional[int] = None
    final_result = "DENIED"

    if cred:
        # Confirm person is ACTIVE too
        person = db.query(Person).filter(Person.id == cred.person_id).first()
        if person and person.status == "ACTIVE":
            person_id = person.id
            final_result = "GRANTED"

    ev = AccessEvent(
        event_time=payload.event_time,
        door_id=payload.door_id,
        card_uid=payload.card_uid,
        person_id=person_id,
        result=final_result,  # ✅ backend decides
        direction=(payload.direction or "UNKNOWN"),
        raw_payload=payload.raw_payload
    )

    db.add(ev)
    db.commit()
    db.refresh(ev)

    return {
        "saved": True,
        "event_id": ev.id,
        "person_id": person_id,
        "result": final_result
    }


# -------------------------
# Events (with filters)
# -------------------------
@app.get("/events")
def list_events(
    db: Session = Depends(get_db),
    limit: int = 50,
    door_id: Optional[int] = None,
    person_id: Optional[int] = None,
    card_uid: Optional[str] = None,
    start: Optional[datetime] = Query(default=None),
    end: Optional[datetime] = Query(default=None),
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



# -------------------------
# Live Events (with person name)
# -------------------------
@app.get("/events_live")
def events_live(
    db: Session = Depends(get_db),
    limit: int = 50,
):
    q = (
        db.query(AccessEvent, Person.name)
        .outerjoin(Person, Person.id == AccessEvent.person_id)
        .order_by(AccessEvent.event_time.desc())
        .limit(limit)
        .all()
    )

    out = []
    for ev, person_name in q:
        out.append({
            "id": ev.id,
            "event_time": ev.event_time.isoformat() if ev.event_time else None,
            "door_id": ev.door_id,
            "card_uid": ev.card_uid,
            "result": ev.result,
            "direction": ev.direction,
            "person_id": ev.person_id,
            "person_name": person_name,
            "raw": ev.raw,
        })
    return out



# =========================
# LIVE EVENTS JSON (for dashboard auto-refresh)
# =========================
@app.get("/dashboard/live-events.json")
def live_events_json(db: Session = Depends(get_db), limit: int = 50):
    # latest events
    events = (
        db.query(AccessEvent)
        .order_by(AccessEvent.event_time.desc())
        .limit(limit)
        .all()
    )

    # load doors + persons once (fast lookup)
    doors = {d.id: d for d in db.query(Door).all()}
    persons = {p.id: p for p in db.query(Person).all()}

    out = []
    for e in events:
        door = doors.get(e.door_id)
        person = persons.get(e.person_id) if e.person_id else None

        out.append({
            "id": e.id,
            "event_time": e.event_time.isoformat() if e.event_time else None,
            "door_id": e.door_id,
            "door_name": door.door_name if door else str(e.door_id),
            "card_uid": e.card_uid,
            "person_id": e.person_id,
            "person_name": person.name if person else None,
            "person_code": person.code if person else None,
            "result": e.result,
            "direction": e.direction,
        })

    return out
