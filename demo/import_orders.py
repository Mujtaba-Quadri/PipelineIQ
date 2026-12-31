"""Small, repeatable interview fixture. No production tables are touched."""
import csv
import sqlite3
import sys
from pathlib import Path
from decimal import Decimal

folder = Path(__file__).resolve().parent
source = folder / sys.argv[1]
with source.open(encoding="utf8") as data:
    rows = list(csv.DictReader(data))
with sqlite3.connect(":memory:") as db:
    db.execute("CREATE TABLE orders(id INTEGER PRIMARY KEY, amount_paise INTEGER NOT NULL CHECK(amount_paise>=0))")
    try:
        db.executemany("INSERT INTO orders VALUES (?,?)",
                       [(int(r["order_id"]),int(Decimal(r["amount_inr"])*100)) for r in rows])
    except sqlite3.IntegrityError as exc:
        db.rollback()
        print("IMPORT FAILED:",exc,"- batch rolled back.")
        sys.exit(1)
    count, total = db.execute("SELECT count(*), sum(amount_paise) FROM orders").fetchone()
    print(f"IMPORT OK: {count} orders, INR {total/100:,.2f} total.")
