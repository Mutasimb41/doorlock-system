import os
import fdb

FB_HOST = "10.10.100.232"
FB_DB_PATH_ON_SERVER = r"C:\EntryPass\P1_server\event\TRANS.FDB"
FB_DSN = f"{FB_HOST}:{FB_DB_PATH_ON_SERVER}"

# Update these if your Firebird client is in different location
FBCLIENT_PATHS = [
    r"C:\Program Files\Firebird\Firebird_2_5\bin\fbclient.dll",
    r"C:\Program Files (x86)\Firebird\Firebird_2_5\fbclient.dll",
    r"C:\firebird\fbclient.dll",
]

CREDENTIALS = [
    ("EntryPass", "EntryPass"),
    ("SYSDBA", "masterkey"),
]

def load_fbclient():
    for p in FBCLIENT_PATHS:
        if os.path.exists(p):
            print(f"Using fbclient.dll: {p} - fb_test.py:23")
            fdb.load_api(p)
            return True
    print("❌ fbclient.dll not found. Install Firebird 2.5 client OR copy fbclient.dll. - fb_test.py:26")
    print("Checked: - fb_test.py:27")
    for p in FBCLIENT_PATHS:
        print("", p)
    return False

def connect_any():
    last_err = None
    for user, pw in CREDENTIALS:
        try:
            print(f"Trying Firebird user='{user}' DSN='{FB_DSN}' - fb_test.py:36")
            con = fdb.connect(dsn=FB_DSN, user=user, password=pw, charset="UTF8")
            print("✅ Connected with user: - fb_test.py:38", user)
            return con
        except Exception as e:
            last_err = e
            print("❌ Failed: - fb_test.py:42", repr(e))
    raise RuntimeError(f"Could not connect. Last error: {repr(last_err)}")

def list_tables(con):
    cur = con.cursor()
    cur.execute("""
        SELECT TRIM(rdb$relation_name)
        FROM rdb$relations
        WHERE rdb$system_flag = 0
        ORDER BY rdb$relation_name
    """)
    tables = [r[0] for r in cur.fetchall()]
    print("\n=== USER TABLES ===")
    for t in tables[:200]:
        print(t)
    print(f"\nTotal tables: {len(tables)}")
    return tables

def show_columns(con, table_name):
    cur = con.cursor()
    cur.execute("""
        SELECT TRIM(rf.rdb$field_name), f.rdb$field_type, f.rdb$field_length
        FROM rdb$relation_fields rf
        JOIN rdb$fields f ON rf.rdb$field_source = f.rdb$field_name
        WHERE rf.rdb$relation_name = ?
        ORDER BY rf.rdb$field_position
    """, (table_name,))
    cols = cur.fetchall()
    print(f"\n=== COLUMNS for {table_name} ===")
    for c in cols:
        print(c)

def main():
    if not load_fbclient():
        return

    try:
        con = connect_any()
    except Exception as e:
        print("\n❌ CONNECT ERROR")
        print(str(e))
        return

    tables = list_tables(con)

    # Try to guess likely tables by name
    guess_keywords = ["TRANS", "EVENT", "LOG", "HIS", "RECORD", "CARD", "DOOR", "CTRL"]
    likely = [t for t in tables if any(k.lower() in t.lower() for k in guess_keywords)]

    print("\n=== LIKELY TABLES ===")
    for t in likely[:50]:
        print(t)

    # Show columns for first 5 likely tables
    for t in likely[:5]:
        show_columns(con, t)

    con.close()
    print("\n✅ Done.")

if __name__ == "__main__":
    main()
