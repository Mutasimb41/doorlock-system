import asyncio
import re
import sqlite3
import csv
import os
import json
from datetime import datetime
from lxml import etree
from urllib import request, error

# ---------------- CONFIG ----------------
HOST = "0.0.0.0"
PORT = 3001

DB_PATH = "entrypass_events.db"
CSV_PATH = "entrypass_events.csv"

# Your FastAPI ingest endpoint (match your uvicorn port)
API_URL = "http://127.0.0.1:8001/device/event"

# Extract complete <Event>...</Event> blocks from a stream
EVENT_RE = re.compile(r"<Event\b.*?</Event>", re.DOTALL | re.IGNORECASE)

# Door name -> door_id mapping (adjust if you add more doors)
DOOR_MAP = {
    "pintu 1": 1,
    # "pintu 2": 2,
}

CSV_FIELDS = [
    "received_at",
    "etype",
    "trdate",
    "trtime",
    "trcode",
    "trdesc",
    "cardno",
    "person_id",
    "ctrlip",
    "ctrlname",
    "devname",
    "api_saved",
    "api_event_id",
]

# ---------------- DB ----------------
def init_db():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    # Create base table (first time)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS access_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        received_at TEXT,
        etype TEXT,
        trdate TEXT,
        trtime TEXT,
        trcode TEXT,
        trdesc TEXT,
        cardno TEXT,
        api_person_id INTEGER,
        api_saved INTEGER,
        api_event_id INTEGER,
        ctrlip TEXT,
        ctrlname TEXT,
        devname TEXT,
        raw_xml TEXT
    )
    """)

    # Auto-migrate: add missing columns safely if table existed earlier
    cur.execute("PRAGMA table_info(access_events)")
    existing_cols = {row[1] for row in cur.fetchall()}

    def add_col(name, coltype):
        if name not in existing_cols:
            cur.execute(f"ALTER TABLE access_events ADD COLUMN {name} {coltype}")

    add_col("etype", "TEXT")
    add_col("api_person_id", "INTEGER")
    add_col("api_saved", "INTEGER")
    add_col("api_event_id", "INTEGER")

    con.commit()
    con.close()

def save_to_db(parsed: dict, api_resp: dict | None):
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    api_saved = None
    api_event_id = None
    api_person_id = None

    if isinstance(api_resp, dict):
        api_saved = 1 if api_resp.get("saved") else 0
        api_event_id = api_resp.get("event_id")
        api_person_id = api_resp.get("person_id")

    cur.execute("""
        INSERT INTO access_events
        (received_at, etype, trdate, trtime, trcode, trdesc, cardno,
         api_person_id, api_saved, api_event_id,
         ctrlip, ctrlname, devname, raw_xml)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        parsed.get("etype"),
        parsed.get("trdate"),
        parsed.get("trtime"),
        parsed.get("trcode"),
        parsed.get("trdesc"),
        parsed.get("cardno"),
        api_person_id,
        api_saved,
        api_event_id,
        parsed.get("ctrlip"),
        parsed.get("ctrlname"),
        parsed.get("devname"),
        parsed.get("raw_xml"),
    ))

    con.commit()
    con.close()

# ---------------- CSV ----------------
async def append_to_csv(row: dict):
    file_exists = os.path.exists(CSV_PATH)

    # Use csv module so commas never break columns
    with open(CSV_PATH, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        if not file_exists:
            writer.writeheader()
        writer.writerow(row)

# ---------------- XML PARSE ----------------
def parse_event_xml(xml_str: str) -> dict:
    data = {
        "etype": None,
        "trdate": None,
        "trtime": None,
        "trcode": None,
        "trdesc": None,
        "cardno": None,
        "ctrlip": None,
        "ctrlname": None,
        "devname": None,
        "raw_xml": xml_str,
    }

    try:
        root = etree.fromstring(xml_str.encode("utf-8", errors="ignore"))

        def get(tag):
            el = root.find(f".//{tag}")
            return el.text.strip() if el is not None and el.text else None

        data["etype"] = get("ETYPE")
        data["trdate"] = get("TRDATE")
        data["trtime"] = get("TRTIME")
        data["trcode"] = get("TRCODE")
        data["trdesc"] = get("TRDESC")
        data["cardno"] = get("CARDNO")
        data["ctrlip"] = get("CTRLIP")
        data["ctrlname"] = get("CTRLNAME")
        data["devname"] = get("DEVNAME") or get("CTRLNAME")

    except Exception:
        pass

    return data

# ---------------- API POST ----------------
def tr_to_datetime(trdate: str | None, trtime: str | None) -> str:
    """
    Convert TRDATE=YYYYMMDD and TRTIME=HHMMSS into ISO string for FastAPI.
    """
    if not trdate or not trtime or len(trdate) != 8:
        return datetime.now().isoformat()

    # pad trtime to 6 chars
    trtime = (trtime or "").strip().zfill(6)
    try:
        dt = datetime.strptime(trdate + trtime, "%Y%m%d%H%M%S")
        return dt.isoformat()
    except Exception:
        return datetime.now().isoformat()

def guess_result_and_direction(trdesc: str | None):
    desc = (trdesc or "").lower()

    # direction
    direction = "UNKNOWN"
    if "entry" in desc:
        direction = "IN"
    elif "exit" in desc:
        direction = "OUT"

    # result (simple heuristic)
    result = "GRANTED"
    if "unknown" in desc or "denied" in desc or "invalid" in desc:
        result = "DENIED"

    return result, direction

def post_to_api(parsed: dict) -> dict | None:
    devname = (parsed.get("devname") or "").strip()
    door_id = DOOR_MAP.get(devname)

    # If door not mapped, don’t break the listener
    if not door_id:
        print(f"[API SKIP] door not mapped for devname='{devname}'. Add it in DOOR_MAP.")
        return None

    event_time = tr_to_datetime(parsed.get("trdate"), parsed.get("trtime"))
    result, direction = guess_result_and_direction(parsed.get("trdesc"))

    payload = {
        "event_time": event_time,
        "door_id": door_id,
        "card_uid": parsed.get("cardno") or "",
        "result": result,
        "direction": direction,
        "raw_payload": parsed.get("raw_xml"),
    }

    print(f"[API] POST {API_URL} dev='{devname}' door_id={door_id}")

    try:
        data = json.dumps(payload).encode("utf-8")
        req = request.Request(API_URL, data=data, headers={"Content-Type": "application/json"})
        with request.urlopen(req, timeout=5) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            return json.loads(body) if body else None
    except error.HTTPError as e:
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            body = ""
        print(f"[API FAIL] HTTPError {e.code}: {body}")
        return None
    except Exception as e:
        print(f"[API FAIL] {e}")
        return None

# ---------------- TCP SERVER ----------------
async def handle_client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
    addr = writer.get_extra_info("peername")
    print(f"[+] Connected: {addr}")

    buffer = ""

    try:
        while True:
            chunk = await reader.read(4096)
            if not chunk:
                break

            text = chunk.decode("utf-8", errors="ignore")
            buffer += text

            while True:
                m = EVENT_RE.search(buffer)
                if not m:
                    if len(buffer) > 5_000_000:
                        buffer = buffer[-200_000:]
                    break

                event_xml = m.group(0)
                buffer = buffer[m.end():]

                parsed = parse_event_xml(event_xml)

                # ✅ Filter: save only transaction events (ETYPE=0)
                if parsed.get("etype") != "0":
                    print(f"[SKIP] ETYPE={parsed.get('etype')} (status / IO event)")
                    continue

                # Post to API (FastAPI) to resolve person_id
                api_resp = post_to_api(parsed)

                # Save to SQLite
                save_to_db(parsed, api_resp)

                # Save to CSV (force cardno as TEXT for Excel)
                api_person_id = api_resp.get("person_id") if isinstance(api_resp, dict) else None
                api_saved = api_resp.get("saved") if isinstance(api_resp, dict) else None
                api_event_id = api_resp.get("event_id") if isinstance(api_resp, dict) else None

                cardno = parsed.get("cardno")
                cardno_excel_text = f"'{cardno}" if cardno else ""

                row = {
                    "received_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                    "etype": parsed.get("etype"),
                    "trdate": parsed.get("trdate"),
                    "trtime": parsed.get("trtime"),
                    "trcode": parsed.get("trcode"),
                    "trdesc": parsed.get("trdesc"),
                    "cardno": cardno_excel_text,      # ✅ prevents 3.04E+09 in Excel
                    "person_id": api_person_id,
                    "ctrlip": parsed.get("ctrlip"),
                    "ctrlname": parsed.get("ctrlname"),
                    "devname": parsed.get("devname"),
                    "api_saved": api_saved,
                    "api_event_id": api_event_id,
                }
                await append_to_csv(row)

                print(
                    f"[TXN] DATE={parsed.get('trdate')} TIME={parsed.get('trtime')} "
                    f"CODE={parsed.get('trcode')} CARD={parsed.get('cardno')} DOOR={parsed.get('devname')} "
                    f"-> person_id={api_person_id} saved={api_saved} event_id={api_event_id}"
                )

    except Exception as e:
        print(f"[!] Error with {addr}: {e}")
    finally:
        writer.close()
        await writer.wait_closed()
        print(f"[-] Disconnected: {addr}")

async def main():
    init_db()
    server = await asyncio.start_server(handle_client, HOST, PORT)
    print(f"✅ Listening on {HOST}:{PORT}")
    async with server:
        await server.serve_forever()

if __name__ == "__main__":
    asyncio.run(main())
