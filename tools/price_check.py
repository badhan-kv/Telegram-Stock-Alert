"""
Run the bot's own price requests live and count retries and failures (BACKLOG.md story 17).

Usage, from any folder:  python tools/price_check.py [--rounds 15] [TICKER ...]
Without tickers, those of the alerts table are used (one full read; needs .env). With tickers,
no database access. Needs the project's Python environment. Sends one Yahoo request per ticker
and round, one at a time, one second apart: 22 tickers x 15 rounds takes about 6 minutes.
Yahoo publishes no limit for this address, so keep the rounds modest. Sends nothing to Telegram.
"""
import argparse
import asyncio
import collections
import logging
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from dotenv import load_dotenv

load_dotenv(os.path.join(ROOT, ".env"))
parser = argparse.ArgumentParser()
parser.add_argument("tickers", nargs="*")
parser.add_argument("--rounds", type=int, default=15)
args = parser.parse_args()
if args.tickers:  # bot.py needs these to import, though nothing is read
    os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
    os.environ.setdefault("SUPABASE_KEY", "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoiYW5vbiJ9.test")

import bot

seen = collections.Counter()


class Count(logging.Handler):
    def emit(self, record):
        message = record.getMessage()
        if message.startswith("Retrying"):
            seen["retried"] += 1
        if message.startswith("No price"):
            seen["failed"] += 1
        if message.startswith(("Retrying", "No price")):
            print(message[:150], flush=True)


async def main():
    tickers = args.tickers or sorted({a["ticker"] for a in await bot.storage.get_all_alerts()})
    start, checks = time.time(), 0
    for _ in range(args.rounds):
        for ticker in tickers:
            await bot.get_price(ticker)
            checks += 1
            await asyncio.sleep(1)
    print("tickers", len(tickers), "checks", checks, "retried", seen["retried"],
          "failed", seen["failed"], "seconds", round(time.time() - start))


for handler in logging.getLogger().handlers:
    handler.setLevel(logging.CRITICAL)
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
bot.logger.addHandler(Count())
asyncio.run(main())
