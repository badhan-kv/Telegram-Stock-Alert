# Backlog

Goal: alerts keep arriving from both a cloud copy and a home PC copy, with one shared list of alerts.

## Design

- The Supabase `alerts` table is the online copy. `alerts.csv` on the home PC mirrors it.
- Telegram commands write to Supabase; the home PC sync brings the changes into the CSV.
- Both copies check prices. A copy sends a notification only if it was the one that removed the alert from Supabase.
- Only one copy receives Telegram commands at a time.

### Change 2026-12-24: home PC is main, cloud copy runs only when it is down

Previous approach (Design above): "Both copies check prices" and "Only one copy receives Telegram commands at a time".

New approach:
- The home PC checks prices, handles commands and writes a heartbeat to Supabase every minute.
- The Render copy sleeps. A Supabase scheduled job (`pg_cron` + `pg_net`) requests the Render URL every 5 minutes only while the heartbeat is older than 5 minutes.
- Once awake, Render checks prices and handles commands only while the heartbeat is stale.
- The cron-job.org ping is removed (affects story 1 once this is live).
- Story 5 covers this. To test first: a `pg_net` request wakes a sleeping Render service.
- Fallback if it does not: keep Render awake with an external ping and idle while the heartbeat is fresh.

## Stories

- [ ] 1. Restore the current deployment: keep-alive ping working, Supabase project active, `/list` answers.
- [x] 2. No duplicate notifications when two copies run (remove first, send second, restore on send failure).
- [x] 3. Two-way sync between `alerts.csv` and Supabase.
  - Columns: `id, ticker, target_price, condition`. New rows are added with `id` left empty.
  - Compare against the last synced state, to tell a deleted row from a new one.
  - A deletion on either side wins over an edit on the other.
  - Back up the CSV before rewriting it. Refuse to sync deletions if the file is empty or unreadable.
  - Report invalid rows and keep them in the file. Retry if the file is open in another program.
  - Accept comma or semicolon separators and decimal commas (spreadsheet locale).
- [ ] 4. Home PC service: starts at boot, restarts after a crash, writes a log. (Scripts written; not installed yet.)
- [x] 5. Command handling failover between cloud and home PC.
- [x] 6. Supabase unreachable: home PC checks prices from the CSV and syncs afterwards. A repeated notification is possible in this case.

## Open questions

- Is the home PC on around the clock? Answered 2026-12-24: mostly on, occasionally off.
- Which copy is the main one? Answered 2026-12-24: the home PC.

Stories 2, 3, 5 and 6 pass `test_sync.py`; not yet verified against the live services.

## Added 2026-12-24

Known traps and their guards: `docs/pitfalls.md`.

- [x] 7. Deploy. Done 2026-12-30: home copy running, Render set to standby.
  - Run `supabase_setup.sql` (resume the project first if paused).
  - Create `.env` on the home PC, deploy the latest commit on Render (the push did not deploy by itself; cause unknown), run `install_home.ps1`.
  - Check `bot.log` and `alerts.csv`, then set `BOT_ROLE=standby` on Render.
- [x] 8. Live test: stop the home copy, confirm the wake job starts Render (check `net._http_response`), `/list` answers, and Render steps back afterwards. Then remove the cron-job.org job and `.github/workflows/keep_alive.yml`, and update README "Option 1".
- [ ] 9. Home copy alive but unable to reach Telegram or Yahoo still reports a heartbeat, so the standby does not take over. Fix wanted: report only when both work (`home_job`).
- [ ] 10. If only the home PC loses the database, both copies are active: repeated notifications and Telegram conflicts are possible.
- [ ] 11. Price lookups from Render may be rate-limited by Yahoo (not verified). Check Render logs. Prices are also fetched one alert at a time; group by ticker.
- [ ] 12. Certificate checking is off for price requests (`verify=False` in `bot.py`).
- [ ] 13. `/delete` has no error message if the database is unreachable (`delete_alert_command`).
- [ ] 14. Decide whether this backlog stays in the public repository.


### Change 2026-12-30: load reduced before first start

Story 3 previously synced every minute, and prices were requested once per alert (story 11). With 1046 alerts on 27 tickers the sync now runs on a CSV edit or every 5 minutes, and prices are requested once per ticker. Story 11 keeps only the check of Render logs for Yahoo blocking.

2026-12-30: home copy installed and running, `alerts.csv` synced (story 4; start at boot not yet tested by a reboot). Remaining for story 7: turn off row level security on `heartbeat`, set `BOT_ROLE=standby` on Render.

2026-12-30 takeover test passed: home bot stopped 20:48:56 UTC, Render logged "taking over" at 20:55:34, price checks ran without failures. Home bot restarted 21:06:59 UTC with a single Telegram conflict at handover. Keep-alive workflow removed; the external ping job is disabled.

- [ ] 15. Confirm the home bot starts by itself after a reboot of the home PC.

### Update 2026-12-30 (end of day)

- Story 1 as first written ("keep-alive ping working") is replaced by the home copy and the wake job (change entry of 2026-12-24). Still open from it: confirm `/list` answers and triggered alerts arrive in Telegram.
- Story 11: no failed price checks on Render during the takeover (short window). If warnings appear: check every 10 or 15 minutes first, then add a fallback source used only when Yahoo fails. Alternating sources by day was considered and rejected. Alpaca covers US listings only.
- Story 15: the user postponed the reboot check until the home PC is set up again after moving house (PC possibly offline for 10 to 15 days). The cloud copy covers until then.
- [ ] 16. Telegram conflict errors at a handover are logged as full tracebacks ("No error handlers are registered"). Fix wanted: an error handler in `bot.py` that logs them in one line.
- [x] 17. Some price requests return nothing ("possibly delisted; no price data found"): 28 failures in 17 check rounds on the home PC on 2026-12-30, different tickers each time, none three times in a row. A repeat request shortly after succeeded for the five tried. Cause not verified (Yahoo throttling or flakiness). Fix wanted: retry once in `get_price` before counting a failure.

  Change 2026-12-31: the empty replies were connection timeouts (10 s) to Yahoo's price address, hidden by yfinance. About 10% of checks failed (285 in 131 rounds), giving warnings for tickers that failed three times in a row. Previous approach, above: retry once in `get_price`. Now: retry once, keep one session on one thread so the connection stays open, and log the real error. On the home PC: a live run of 330 checks had 1 retry and no failures; the first 45 minutes after the restart (10 rounds) had 1 retry and no failures.

  Update 2026-12-31 (about 3 h after the restart, `tools/log_failures.py`): 38 rounds, 836 checks, 5 retries, 2 failed checks, no warning. All 5 retries and both failures were ETN, the first request of each round; see story 18. `/fetch AAPL` worked in Telegram (checked by the user); `/list` not reported. Results: `tools/price_check.py`, `tools/yahoo_timeouts.py`.

- [ ] 18. The first price request of a check round still times out now and then: since the restart, 5 of 38 rounds needed a retry and in 2 the retry timed out too, always ETN, 10 s after the round started. Hypothesis, not tested: the connection kept from the previous round has gone dead during the 5 idle minutes. ETN also failed most often before the fix (24 of 304). Fix wanted (in `fetch_history`): find out with a test after a 5 minute pause, then for example retry on a new session, or retry a second time.
- [ ] 19. Not confirmed: that the Render copy runs the new price code (it answers after the push; its log was not read) and behaves the same from there. Check the Render log for "Retrying" or "No price" lines after its next takeover.

### Update 2027-01-02: home PC being switched off for the move

- State shortly before, about 15:22 home time (14:22 UTC): task `StockAlertBot` Running, heartbeat 24 s old, 1041 alerts on 22 tickers, none with a failed check, price checks skipped (weekend). The cloud copy answered HTTP 200 after 32.6 s, as expected from a sleeping service.
- Expected: the cloud copy takes over without any manual step. Not checked this time: the Supabase wake job itself (last seen working in the takeover test of 2026-12-30, about 7 minutes after the home bot stopped).
- To confirm: about 15 minutes after the shutdown, send `/list` to the bot. Not yet reported (also relevant to story 19).
- Once the PC is set up again (story 15): check that the bot started at boot, that the cloud copy stepped back and that `alerts.csv` synced.
