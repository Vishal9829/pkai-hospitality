-- Run this in Supabase SQL Editor (Free Tier Realtime Queue ONLY)
CREATE TABLE IF NOT EXISTS public.live_events (
  id BIGSERIAL PRIMARY KEY,
  tenant_id INTEGER NOT NULL,
  event_type TEXT NOT NULL, -- 'order' | 'checkin' | 'manager_alert'
  ref_id INTEGER NOT NULL,
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE public.live_events ENABLE ROW LEVEL SECURITY;

-- Allow dashboard anon client to subscribe & read live_events
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_policies WHERE tablename = 'live_events' AND policyname = 'Allow public read live_events'
  ) THEN
    CREATE POLICY "Allow public read live_events" ON public.live_events FOR SELECT USING (true);
  END IF;
END $$;

-- Enable Realtime on live_events
ALTER PUBLICATION supabase_realtime ADD TABLE public.live_events;
