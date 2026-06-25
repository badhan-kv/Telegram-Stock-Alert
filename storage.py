import os
import asyncio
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
            query.execute()
        await asyncio.to_thread(_delete)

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

    async def update_fail_count(self, alert_id, fail_count):
        def _update():
            self.supabase.table("alerts").update({"fail_count": fail_count}).eq("id", alert_id).execute()
        await asyncio.to_thread(_update)
