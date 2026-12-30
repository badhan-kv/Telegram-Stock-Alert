"""
Summarise the online alerts table and the age of the home copy's heartbeat (BACKLOG.md stories 7-11).

Usage, from any folder:  python tools/db_status.py
Needs the project's Python environment and .env (SUPABASE_URL, SUPABASE_KEY, ALLOWED_USER_ID).
Read only. One full read of the table (about 130 KB for 1046 alerts), which counts towards
the database's monthly transfer allowance. Prints counts only, no alert contents or keys.
"""
import asyncio
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dotenv import load_dotenv

load_dotenv(os.path.join(ROOT, ".env"))

from storage import StorageManager


async def main():
    storage = StorageManager()
    rows = await storage.get_all_alerts()
    me = os.getenv("ALLOWED_USER_ID")
    print("alerts:", len(rows), "of the allowed user:", sum(str(r["user_id"]) == me for r in rows))
    print("unique tickers:", len({r["ticker"] for r in rows}))
    print("with failed checks:", sum((r["fail_count"] or 0) > 0 for r in rows),
          "three or more:", sum((r["fail_count"] or 0) >= 3 for r in rows))
    print("size as JSON, bytes:", len(json.dumps(rows)))
    print("heartbeat age, seconds:", await storage.heartbeat_age())


asyncio.run(main())
