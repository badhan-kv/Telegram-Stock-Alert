-- Run once in the Supabase SQL Editor. Safe to run again.
-- Replace the URL below if the Render address is different.
-- If the editor offers to enable row level security, run without it.

create table if not exists heartbeat (
    id int primary key,
    last_seen timestamptz not null
);
alter table heartbeat disable row level security;
grant select, insert, update on heartbeat to anon, authenticated, service_role;

create extension if not exists pg_cron;
create extension if not exists pg_net;

-- Every 5 minutes: call the backup copy only if the home copy has stopped reporting.
select cron.schedule(
    'wake-standby',
    '*/5 * * * *',
    $$
    select net.http_get(
        url := 'https://telegram-stock-alert.onrender.com',
        timeout_milliseconds := 90000
    )
    where not exists (
        select 1 from heartbeat
        where id = 1 and last_seen > now() - interval '5 minutes'
    );
    $$
);
