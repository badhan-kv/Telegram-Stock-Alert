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
