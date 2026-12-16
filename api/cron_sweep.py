"""Daily 4:00 AM cron job: sweep unarchived Supabase live_events >24h old."""
from datetime import datetime, timedelta, timezone
import requests
from config import Config
from db import execute, fetch_one


def sweep():
    if not Config.SUPABASE_URL or not (Config.SUPABASE_SERVICE_KEY or Config.SUPABASE_ANON_KEY):
        print("Supabase not configured; skipping sweep.")
        return

    key = Config.SUPABASE_SERVICE_KEY or Config.SUPABASE_ANON_KEY
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()

    resp = requests.get(
        f"{Config.SUPABASE_URL}/rest/v1/live_events",
        headers=headers,
        params={"created_at": f"lt.{cutoff}"},
        timeout=10,
    )
    if not resp.ok:
        print(f"Supabase fetch failed: {resp.status_code}")
        return

    rows = resp.json() or []
    swept = 0
    for ev in rows:
        ev_type = ev.get("event_type")
        ref_id = ev.get("ref_id")
        if ev_type == "order" and ref_id:
            row = fetch_one("SELECT status FROM orders WHERE id = %s", (ref_id,))
            if row and row["status"] == "pending":
                execute("UPDATE orders SET status = 'completed' WHERE id = %s", (ref_id,))
        elif ev_type == "checkin" and ref_id:
            row = fetch_one("SELECT status FROM guest_logs WHERE id = %s", (ref_id,))
            if row and row["status"] == "pending":
                execute("UPDATE guest_logs SET status = 'verified' WHERE id = %s", (ref_id,))

        del_resp = requests.delete(
            f"{Config.SUPABASE_URL}/rest/v1/live_events",
            headers=headers,
            params={"id": f"eq.{ev['id']}"},
            timeout=5,
        )
        if del_resp.ok:
            swept += 1

    print(f"Swept {swept} stale live_events (>24h).")


if __name__ == "__main__":
    sweep()
