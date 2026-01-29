from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import RedirectResponse, HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from typing import Optional
from datetime import datetime

from db import get_db
from models import Person, Credential, Door, AccessEvent
from auth import verify_admin, require_login

router = APIRouter()
templates = Jinja2Templates(directory="templates")


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": None})


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
):
    if not verify_admin(username, password):
        return templates.TemplateResponse(
            "login.html",
            {"request": request, "error": "Invalid login"},
            status_code=401,
        )

    request.session["user"] = username
    return RedirectResponse(url="/dashboard", status_code=302)


@router.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=302)


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard_home(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    return RedirectResponse(url="/dashboard/events/live", status_code=302)


# ---- Live Events (HTML page) ----
@router.get("/dashboard/events/live", response_class=HTMLResponse)
def live_events(request: Request, db: Session = Depends(get_db)):
    redirect = require_login(request)
    if redirect:
        return redirect

    events = db.query(AccessEvent).order_by(AccessEvent.event_time.desc()).limit(50).all()
    doors = {d.id: d for d in db.query(Door).all()}
    persons = {p.id: p for p in db.query(Person).all()}

    return templates.TemplateResponse(
        "live_events.html",
        {"request": request, "events": events, "doors": doors, "persons": persons},
    )


# ---- Live Events JSON (used by your JS auto-refresh) ----
@router.get("/dashboard/live-events.json")
def live_events_json(request: Request, db: Session = Depends(get_db), limit: int = 50):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"detail": "Not logged in"}, status_code=401)

    limit = max(1, min(int(limit or 50), 200))

    events = (
        db.query(AccessEvent)
        .order_by(AccessEvent.event_time.desc())
        .limit(limit)
        .all()
    )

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
            "door_name": door.door_name if door else None,
            "card_uid": e.card_uid,
            "person_id": e.person_id,
            "person_name": person.name if person else None,
            "person_code": person.code if person else None,
            "result": e.result,
            "direction": e.direction,
        })

    resp = JSONResponse(out)
    resp.headers["Cache-Control"] = "no-store"
    return resp


# ---- Search Events ----
@router.get("/dashboard/events/search", response_class=HTMLResponse)
def search_events_page(request: Request, db: Session = Depends(get_db)):
    redirect = require_login(request)
    if redirect:
        return redirect

    doors = db.query(Door).order_by(Door.id.asc()).all()
    persons = db.query(Person).order_by(Person.id.desc()).limit(200).all()

    return templates.TemplateResponse(
        "search_events.html",
        {
            "request": request,
            "doors": doors,
            "persons": persons,
            "events": [],
            "doors_map": {d.id: d for d in doors},
            "persons_map": {p.id: p for p in persons},
            "form": None,
        },
    )


@router.post("/dashboard/events/search", response_class=HTMLResponse)
def search_events_submit(
    request: Request,
    db: Session = Depends(get_db),
    door_id: Optional[int] = Form(None),
    person_id: Optional[int] = Form(None),
    card_uid: Optional[str] = Form(None),
    start: Optional[str] = Form(None),
    end: Optional[str] = Form(None),
):
    redirect = require_login(request)
    if redirect:
        return redirect

    q = db.query(AccessEvent)

    if door_id:
        q = q.filter(AccessEvent.door_id == door_id)
    if person_id:
        q = q.filter(AccessEvent.person_id == person_id)
    if card_uid:
        q = q.filter(AccessEvent.card_uid == card_uid.strip())

    def parse_dt(s: Optional[str]) -> Optional[datetime]:
        if not s:
            return None
        return datetime.fromisoformat(s)

    start_dt = parse_dt(start)
    end_dt = parse_dt(end)

    if start_dt:
        q = q.filter(AccessEvent.event_time >= start_dt)
    if end_dt:
        q = q.filter(AccessEvent.event_time <= end_dt)

    events = q.order_by(AccessEvent.event_time.desc()).limit(200).all()

    doors = db.query(Door).order_by(Door.id.asc()).all()
    persons = db.query(Person).order_by(Person.id.desc()).limit(200).all()

    doors_map = {d.id: d for d in doors}
    persons_map = {p.id: p for p in persons}

    return templates.TemplateResponse(
        "search_events.html",
        {
            "request": request,
            "doors": doors,
            "persons": persons,
            "events": events,
            "doors_map": doors_map,
            "persons_map": persons_map,
            "form": {
                "door_id": door_id,
                "person_id": person_id,
                "card_uid": card_uid,
                "start": start,
                "end": end,
            },
        },
    )


# ---- Add Person ----
@router.get("/dashboard/persons/add", response_class=HTMLResponse)
def add_person_page(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    return templates.TemplateResponse("add_person.html", {"request": request, "error": None})


@router.post("/dashboard/persons/add")
def add_person_submit(
    request: Request,
    db: Session = Depends(get_db),
    name: str = Form(...),
    type: str = Form(...),
    code: str = Form(...),
):
    redirect = require_login(request)
    if redirect:
        return redirect

    if type not in ("student", "staff"):
        return templates.TemplateResponse(
            "add_person.html",
            {"request": request, "error": "Type must be student or staff"},
            status_code=400,
        )

    existing = db.query(Person).filter(Person.code == code).first()
    if existing:
        return templates.TemplateResponse(
            "add_person.html",
            {"request": request, "error": "Code already exists"},
            status_code=400,
        )

    p = Person(name=name, type=type, code=code, status="ACTIVE")
    db.add(p)
    db.commit()

    return RedirectResponse(url="/dashboard/events/live", status_code=302)


# ---- Assign Card ----
@router.get("/dashboard/credentials/assign", response_class=HTMLResponse)
def assign_card_page(request: Request, db: Session = Depends(get_db)):
    redirect = require_login(request)
    if redirect:
        return redirect

    persons = db.query(Person).order_by(Person.id.desc()).limit(200).all()
    return templates.TemplateResponse("assign_card.html", {"request": request, "persons": persons, "error": None})


@router.post("/dashboard/credentials/assign")
def assign_card_submit(
    request: Request,
    db: Session = Depends(get_db),
    person_id: int = Form(...),
    card_uid: str = Form(...),
):
    redirect = require_login(request)
    if redirect:
        return redirect

    existing = db.query(Credential).filter(Credential.card_uid == card_uid).first()
    if existing:
        persons = db.query(Person).order_by(Person.id.desc()).limit(200).all()
        return templates.TemplateResponse(
            "assign_card.html",
            {"request": request, "persons": persons, "error": "Card UID already assigned"},
            status_code=400,
        )

    c = Credential(person_id=person_id, card_uid=card_uid.strip(), type="CARD", status="ACTIVE")
    db.add(c)
    db.commit()

    return RedirectResponse(url="/dashboard/events/live", status_code=302)


# ---- Door status ----
@router.get("/dashboard/doors", response_class=HTMLResponse)
def doors_page(request: Request, db: Session = Depends(get_db)):
    redirect = require_login(request)
    if redirect:
        return redirect

    doors = db.query(Door).order_by(Door.id.asc()).all()

    last_events = {}
    for d in doors:
        last_events[d.id] = (
            db.query(AccessEvent)
            .filter(AccessEvent.door_id == d.id)
            .order_by(AccessEvent.event_time.desc())
            .first()
        )

    return templates.TemplateResponse(
        "doors.html",
        {"request": request, "doors": doors, "last_events": last_events},
    )
