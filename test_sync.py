"""Tests for CSV sync, duplicate protection and takeover. No network needed: python -m pytest test_sync.py"""
import asyncio
import logging
import os
import threading
import urllib.request
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pandas as pd
import pytest

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_KEY", "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoiYW5vbiJ9.test")

import bot
from csv_sync import CsvAlerts

USER = 1
HEADER = "id,ticker,target_price,condition\n"


class FakeStorage:
    def __init__(self):
        self.rows, self.next_id, self.age, self.down = {}, 1, None, False

    def _check(self):
        if self.down:
            raise ConnectionError("down")

    async def add_alert(self, user_id, ticker, price, condition):
        self._check()
        row = {"id": self.next_id, "user_id": user_id, "ticker": ticker,
               "target_price": float(price), "condition": condition, "fail_count": 0}
        self.rows[self.next_id] = row
        self.next_id += 1
        return [dict(row)]

    async def list_user_alerts(self, user_id):
        self._check()
        return [dict(r) for r in self.rows.values()]

    get_all = list_user_alerts

    async def get_all_alerts(self):
        return await self.list_user_alerts(USER)

    async def delete_alert(self, alert_id, user_id=None):
        self._check()
        row = self.rows.pop(alert_id, None)
        return [row] if row else []

    async def restore_alert(self, alert):
        self.rows[alert["id"]] = dict(alert)

    async def update_alert(self, alert_id, user_id, ticker, price, condition):
        self.rows[alert_id].update(ticker=ticker, target_price=price, condition=condition)

    async def set_fail_count(self, alert_ids, fail_count):
        for alert_id in alert_ids:
            self.rows[alert_id]["fail_count"] = fail_count

    async def beat(self):
        self._check()

    async def heartbeat_age(self):
        return self.age


@pytest.fixture
def env(tmp_path):
    store, sheet = FakeStorage(), CsvAlerts(str(tmp_path / "alerts.csv"))

    def sync():
        return asyncio.run(sheet.sync(store, USER))

    def write(body):
        open(sheet.path, "w", encoding="utf-8").write(body)

    def lines():
        return open(sheet.path, encoding="utf-8-sig").read().splitlines()[1:]

    def add(ticker, price, condition="above"):
        asyncio.run(store.add_alert(USER, ticker, price, condition))

    return SimpleNamespace(store=store, sheet=sheet, sync=sync, write=write, lines=lines, add=add)


def test_both_directions(env):
    env.add("AAPL", 150)
    env.sync()
    assert env.lines() == ["1,AAPL,150.0,above"]
    env.write(HEADER + "1,AAPL,150.0,above\n,msft,300,Below\n")
    env.sync()
    assert env.store.rows[2]["ticker"] == "MSFT"
    assert env.lines() == ["1,AAPL,150.0,above", "2,MSFT,300.0,below"]


def test_delete_and_edit(env):
    env.add("AAPL", 150)
    env.add("MSFT", 300)
    env.sync()
    env.write(HEADER + "1,AAPL,175,above\n")
    env.sync()
    assert list(env.store.rows) == [1] and env.store.rows[1]["target_price"] == 175
    del env.store.rows[1]
    env.sync()
    assert env.lines() == []


@pytest.mark.parametrize("body", ["", "garbage\n", HEADER])
def test_damaged_file_keeps_online_alerts(env, body):
    env.add("AAPL", 150)
    env.add("MSFT", 300)
    env.sync()
    env.write(body)
    env.sync()
    assert len(env.store.rows) == 2


def test_missing_file_is_recreated(env):
    env.add("AAPL", 150)
    env.add("MSFT", 300)
    env.sync()
    os.remove(env.sheet.path)
    env.sync()
    assert len(env.store.rows) == 2 and len(env.lines()) == 2


def test_import_without_ids_does_not_duplicate(env):
    env.add("AAPL", 150)
    env.write(HEADER + ",AAPL,150,above\n")
    env.sync()
    assert len(env.store.rows) == 1 and env.lines() == ["1,AAPL,150.0,above"]


def test_invalid_row_is_kept_and_protected(env):
    env.add("AAPL", 150)
    env.sync()
    env.write(HEADER + "1,AAPL,abc,above\n,TSLA,10,sideways\n")
    env.sync()
    assert list(env.store.rows) == [1]
    assert env.lines() == ["1,AAPL,abc,above", ",TSLA,10,sideways"]


def test_semicolons_and_decimal_commas(env):
    env.write("id;ticker;target_price;condition\n;SAP.DE;170,5;above\n")
    env.sync()
    assert env.store.rows[1]["target_price"] == 170.5
    assert env.lines() == ["1;SAP.DE;170.5;above"]


def test_locked_file_does_not_insert_twice(env, monkeypatch):
    env.write(HEADER + ",AAPL,150,above\n")
    real = os.replace

    def locked(source, target):
        if target == env.sheet.path:
            raise PermissionError()
        real(source, target)

    monkeypatch.setattr(os, "replace", locked)
    assert not env.sync()
    env.sync()
    assert len(env.store.rows) == 1
    env.store.rows.clear()  # triggered while the file is still locked
    env.sync()
    assert env.store.rows == {}
    monkeypatch.setattr(os, "replace", real)
    env.sync()
    assert env.store.rows == {} and env.lines() == []


def context():
    return SimpleNamespace(bot=SimpleNamespace(send_message=AsyncMock()))


@pytest.fixture
def wired(env, monkeypatch):
    monkeypatch.setattr(bot, "storage", env.store)
    monkeypatch.setattr(bot, "csv_alerts", env.sheet)
    monkeypatch.setattr(bot, "offline_sent", set())
    monkeypatch.setattr(bot, "is_global_trading_week", lambda: True)
    monkeypatch.setattr(bot, "get_price", AsyncMock(return_value=200.0))
    monkeypatch.setattr(bot, "ALLOWED_USER_ID", str(USER))
    monkeypatch.setattr(bot, "ROLE", "home")
    return env


def test_two_copies_send_one_message(wired):
    wired.add("AAPL", 150)
    first, second = context(), context()

    async def both():
        await asyncio.gather(bot.check_prices_job(first), bot.check_prices_job(second))

    asyncio.run(both())
    assert first.bot.send_message.await_count + second.bot.send_message.await_count == 1


def test_failed_send_restores_alert(wired):
    wired.add("AAPL", 150)
    ctx = context()
    ctx.bot.send_message.side_effect = OSError("no network")
    asyncio.run(bot.check_prices_job(ctx))
    assert list(wired.store.rows) == [1]


def test_offline_alert_is_sent_once_and_synced_later(wired):
    wired.add("AAPL", 150)
    wired.sync()
    wired.store.down = True
    ctx = context()
    asyncio.run(bot.check_prices_job(ctx))
    asyncio.run(bot.check_prices_job(ctx))
    assert ctx.bot.send_message.await_count == 1
    wired.store.down = False
    wired.sync()
    assert wired.store.rows == {}


def test_standby_takes_over_and_steps_back(wired):
    jobs = []
    updater = MagicMock(running=False)

    async def start(**kwargs):
        updater.running = True

    async def stop():
        updater.running = False

    updater.start_polling, updater.stop = start, stop
    queue = MagicMock()
    queue.get_jobs_by_name.side_effect = lambda name: list(jobs)
    queue.run_repeating.side_effect = lambda *a, **k: jobs.append(MagicMock(schedule_removal=jobs.clear))
    ctx = SimpleNamespace(application=SimpleNamespace(updater=updater, job_queue=queue))

    for age, active in [(30, False), (600, True), (600, True), (20, False), (None, True)]:
        wired.store.age = age
        asyncio.run(bot.standby_job(ctx))
        assert updater.running is active and len(jobs) == int(active)


def test_web_server_answers_head_and_get():
    server = bot.HTTPServer(("127.0.0.1", 0), bot.DummyHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/"
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for method in ("HEAD", "GET"):
            assert opener.open(urllib.request.Request(url, method=method), timeout=10).status == 200
    finally:
        server.shutdown()
        server.server_close()


def test_request_urls_are_not_logged():
    """The Telegram token is part of every request URL."""
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING


def test_one_price_request_and_one_warning_per_ticker(wired):
    for price in range(300, 350):
        wired.add("AAPL", price)
    wired.add("MSFT", 300)
    ctx = context()
    asyncio.run(bot.check_prices_job(ctx))
    assert bot.get_price.await_count == 2

    bot.get_price.return_value = None
    for _ in range(4):
        asyncio.run(bot.check_prices_job(ctx))
    assert ctx.bot.send_message.await_count == 2  # one per ticker, not per alert
    assert {r["fail_count"] for r in wired.store.rows.values()} == {4}


def test_unchanged_file_is_not_synced_every_minute(wired, monkeypatch):
    monkeypatch.setattr(bot, "ALERTS_CSV", wired.sheet.path)
    monkeypatch.setattr(bot, "last_sync", 0.0)
    monkeypatch.setattr(bot, "synced_mtime", None)
    reads = AsyncMock(side_effect=wired.store.list_user_alerts)
    wired.add("AAPL", 150)
    wired.store.list_user_alerts = reads
    for _ in range(3):
        asyncio.run(bot.home_job(None))
    assert reads.await_count == 1
    os.utime(wired.sheet.path, (1, 1))
    asyncio.run(bot.home_job(None))
    assert reads.await_count == 2


def test_failing_heartbeat_does_not_block_sync(wired, monkeypatch):
    monkeypatch.setattr(bot, "ALERTS_CSV", wired.sheet.path)
    monkeypatch.setattr(bot, "synced_mtime", None)
    monkeypatch.setattr(bot, "last_sync", 0.0)
    wired.add("AAPL", 150)
    wired.store.beat = AsyncMock(side_effect=PermissionError("row-level security"))
    asyncio.run(bot.home_job(None))
    assert wired.lines() == ["1,AAPL,150.0,above"]


def yahoo(monkeypatch, *outcomes):
    """Make each price request return or raise the next outcome; returns the sessions used."""
    queue, sessions = list(outcomes), []

    def ticker(symbol, session):
        sessions.append(session)

        def history(period):
            outcome = queue.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return pd.DataFrame({"Close": outcome})

        return SimpleNamespace(history=history)

    monkeypatch.setattr(bot.yf, "Ticker", ticker)
    return sessions


@pytest.mark.parametrize("first", [TimeoutError("timed out"), []])
def test_failed_price_request_is_retried_once(monkeypatch, first):
    sessions = yahoo(monkeypatch, first, [12.5])
    assert asyncio.run(bot.get_price("AAPL")) == 12.5
    assert len(sessions) == 2


def test_price_is_none_after_two_failures(monkeypatch, caplog):
    sessions = yahoo(monkeypatch, TimeoutError("timed out"), TimeoutError("timed out"))
    assert asyncio.run(bot.get_price("AAPL")) is None
    assert len(sessions) == 2 and "timed out" in caplog.text


def test_price_requests_share_one_session(monkeypatch):
    sessions = yahoo(monkeypatch, [1.0], [2.0])
    asyncio.run(bot.get_price("AAPL"))
    asyncio.run(bot.get_price("MSFT"))
    assert sessions[0] is sessions[1]


def test_price_errors_are_not_hidden():
    """Hidden errors made connection timeouts look like delisted tickers."""
    assert bot.yf.config.debug.hide_exceptions is False
