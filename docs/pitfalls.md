# Pitfalls

Read before changing the bot (`bot.py`), the CSV sync (`csv_sync.py`), storage or the deployment. Guards are in `test_sync.py`. Entries dated 2026-12-24.

## Hosting

| Symptom | Cause | Fix and where | Guard / status |
|---|---|---|---|
| Bot silently stops | Render free service sleeps after 15 min without inbound requests ([docs](https://render.com/docs/free), read 2026-12-24); Telegram polling is outbound and does not count | `supabase_setup.sql` wake job, `BOT_ROLE=standby` | Takeover tested 2026-12-30 |
| Keep-alive ping stops by itself | GitHub disables scheduled workflows in inactive repositories (seen: `disabled_inactivity`) | No reliance on GitHub Actions | Workflow removed 2026-12-30 |
| Ping may fail on a sleeping service | Wake-up took 44 s; cron-job.org limit is 30 s ([FAQ](https://cron-job.org/faq/), read 2026-12-24) | Wake job uses `timeout_milliseconds := 90000` | Wake-up by `pg_net` tested 2026-12-30 |
| Pingers using HEAD got 501 | Web server only handled GET | `DummyHandler.do_HEAD` in `bot.py` | `test_web_server_answers_head_and_get` |
| Free Supabase project paused | 7 days of low activity ([docs](https://supabase.com/docs/guides/platform/free-project-pausing), read 2026-12-24) | Home heartbeat every minute | Live 2026-12-30 |

## Bot

| Symptom | Cause | Fix and where | Guard |
|---|---|---|---|
| Telegram token written to logs | `httpx` logs request URLs at INFO | `httpx` logger set to WARNING in `bot.py` | `test_request_urls_are_not_logged` |
| Same alert sent twice by two copies | Both read it before either deletes it | `delete_alert` returns the removed row; only that copy sends; `restore_alert` on send failure | `test_two_copies_send_one_message`, `test_failed_send_restores_alert` |
| Conflict errors from Telegram | Two copies reading updates | Standby reads only while the heartbeat is stale | `test_standby_takes_over_and_steps_back` |
| Warnings "Failed to fetch price data"; log said `possibly delisted; no price data found` | Connections to Yahoo sometimes time out after 10 s (seen 2026-12-31, why is unknown); yfinance hid the error behind that message | `bot.py`: one shared session on one thread, one retry, `hide_exceptions = False` so the log shows the real error | `test_failed_price_request_is_retried_once`, `test_price_requests_share_one_session`, `test_price_errors_are_not_hidden`; `yfinance>=1.9.0` in `requirements.txt`. Partly open: BACKLOG story 18 |

## CSV sync

| Risk | Fix and where (`CsvAlerts.sync`) | Guard |
|---|---|---|
| File open in Excel: row inserted again each cycle, or a triggered alert re-created | Inserted ids saved as `pending` at once | `test_locked_file_does_not_insert_twice` |
| Emptied or damaged file deletes online alerts | No sync for unreadable files; header-only file does not delete more than one alert | `test_damaged_file_keeps_online_alerts`, `test_missing_file_is_recreated` |
| Importing a CSV without ids duplicates alerts | Identical online alert is adopted | `test_import_without_ids_does_not_duplicate` |
| Unreadable row treated as deleted | Its id is protected, row kept | `test_invalid_row_is_kept_and_protected` |
| Spreadsheet writes `;` and decimal commas | Delimiter detected, commas converted | `test_semicolons_and_decimal_commas` |

## Home PC
- Commands sent over SSH lose double quotes, so multi-part PowerShell fails to parse. Pipe the script instead (`ssh user@home-pc 'powershell -NoProfile -Command -' < script.ps1`), with a blank line after every multi-line block (a block without one printed nothing, 2026-12-31). Python: `ssh user@home-pc '.venv\Scripts\python.exe -' < script.py`.
- `python` on a fresh Windows install can be the Store alias; use `py -3` to create the environment (`install_home.ps1`).

## Load (2026-12-30: 1046 alerts on 27 tickers, about 130 KB as JSON)

| Risk | Cause | Fix and where | Guard |
|---|---|---|---|
| Yahoo rate limit, slow checks, a flood of warnings | One price request and one warning per alert | `check_prices_job` and the offline check request each ticker once; warning once per ticker | `test_one_price_request_and_one_warning_per_ticker` |
| Supabase transfer allowance exceeded (5 GB a month on the free plan, [docs](https://supabase.com/docs/guides/platform/manage-your-usage/egress), read 2026-12-30) | Reading the whole table every minute is about 5.6 GB a month | `home_job` syncs on a file edit or every 5 minutes (`SYNC_INTERVAL`) | `test_unchanged_file_is_not_synced_every_minute` |

Every new regular read of the `alerts` table adds about 1.1 GB a month at a 5 minute interval.

## Setup (2026-12-30)

| Symptom | Cause | Fix and where | Guard |
|---|---|---|---|
| `new row violates row-level security policy for table "heartbeat"` | Row level security was on for the new table after running the setup script (likely the SQL Editor's offer to enable it) | `alter table heartbeat disable row level security;` | Error "Heartbeat failed" in `bot.log` |
| A failing heartbeat also stopped the CSV sync | Both in one `try` | Separate error handling in `home_job` | `test_failing_heartbeat_does_not_block_sync` |
| Restarting the task left the old bot running with old code | `Stop-ScheduledTask` ends the PowerShell wrapper but not its child processes | `run_home.ps1` ends leftover copies before starting | New "Starting bot" line in `bot.log` after a restart |

| No editor window over SSH; `notepad .env` seemed to do nothing | An SSH session has no desktop | `tools/make_env.ps1` | README setup step 2 |
| Setting `BOT_ROLE` could not be found in Render | "Environment" shows only inside a service; "Environment Groups" is something else | README setup step 3 | none |

Status on 2026-12-30: the leftover-process clean-up in `run_home.ps1` has not yet been exercised with a real leftover process.
