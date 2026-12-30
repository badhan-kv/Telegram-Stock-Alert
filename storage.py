import os
import asyncio
import datetime
from supabase import create_client, Client

class StorageManager:
    def __init__(self):
        url: str = os.getenv("SUPABASE_URL")
        key: str = os.getenv("SUPABASE_KEY")
        if not url or not key:
            raise ValueError("SUPABASE_URL and SUPABASE_KEY must be set in environment variables.")
        self.supabase: Client = create_client(url, key)

    async def add_alert(self, user_id, ticker, target_price, condition):
        def _add():
            response = self.supabase.table("alerts").insert({
                "user_id": user_id,
                "ticker": ticker,
                "target_price": target_price,
                "condition": condition,
                "fail_count": 0
            }).execute()
            return response.data
        return await asyncio.to_thread(_add)

    async def list_user_alerts(self, user_id):
        def _list():
            all_data = []
            offset = 0
            limit = 1000
            while True:
                response = self.supabase.table("alerts").select("*").eq("user_id", user_id)\
                    .order("id").range(offset, offset + limit - 1).execute()
                if not response.data:
                    break
                all_data.extend(response.data)
                if len(response.data) < limit:
                    break
                offset += limit
            return all_data
        return await asyncio.to_thread(_list)

    async def delete_alert(self, alert_id, user_id=None):
        def _delete():
            query = self.supabase.table("alerts").delete().eq("id", alert_id)
            if user_id is not None:
                query = query.eq("user_id", user_id)
            return query.execute().data
        return await asyncio.to_thread(_delete)

    async def restore_alert(self, alert):
        """Put back an alert (with its old id) whose notification could not be sent."""
        def _restore():
            self.supabase.table("alerts").insert(alert).execute()
        await asyncio.to_thread(_restore)

    async def update_alert(self, alert_id, user_id, ticker, target_price, condition):
        def _update():
            self.supabase.table("alerts").update({
                "ticker": ticker,
                "target_price": target_price,
                "condition": condition,
                "fail_count": 0
            }).eq("id", alert_id).eq("user_id", user_id).execute()
        await asyncio.to_thread(_update)

    async def beat(self):
        """Record that the home copy is alive."""
        def _beat():
            now = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self.supabase.table("heartbeat").upsert({"id": 1, "last_seen": now}).execute()
        await asyncio.to_thread(_beat)

    async def heartbeat_age(self):
        """Seconds since the home copy last reported, or None if it never has."""
        def _read():
            data = self.supabase.table("heartbeat").select("last_seen").eq("id", 1).execute().data
            if not data:
                return None
            last_seen = datetime.datetime.fromisoformat(data[0]["last_seen"])
            return (datetime.datetime.now(datetime.timezone.utc) - last_seen).total_seconds()
        return await asyncio.to_thread(_read)

    async def delete_alerts_by_ticker(self, ticker, user_id):
        def _delete_by_ticker():
            self.supabase.table("alerts").delete().eq("ticker", ticker).eq("user_id", user_id).execute()
        await asyncio.to_thread(_delete_by_ticker)

    async def get_all_alerts(self):
        def _get_all():
            all_data = []
            offset = 0
            limit = 1000
            while True:
                response = self.supabase.table("alerts").select("*").order("id").range(offset, offset + limit - 1).execute()
                if not response.data:
                    break
                all_data.extend(response.data)
                if len(response.data) < limit:
                    break
                offset += limit
            return all_data
        return await asyncio.to_thread(_get_all)

    async def set_fail_count(self, alert_ids, fail_count):
        def _update():
            # In batches, to keep the request URL short.
            for start in range(0, len(alert_ids), 200):
                self.supabase.table("alerts").update({"fail_count": fail_count})\
                    .in_("id", alert_ids[start:start + 200]).execute()
        await asyncio.to_thread(_update)
