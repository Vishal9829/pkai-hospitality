# Execution Phases Checklist

## Phase 0: Context Initialization
- [x] Create `/docs` (`prd.md`, `architecture.md`, `rules.md`, `phases.md`, `memory.md`)
- [x] Initialize `/api` and `/public_html` directories

## Phase 1: Infrastructure Setup via Edge (`browserskill`)
- [x] **Cloudflare R2:** Create private bucket (`guest-ids-private`)
- [x] **Cloudflare R2:** Configure CORS policy (`PUT`, `GET`, `HEAD`, `https://pkai.in`, `https://www.pkai.in`, `Content-Type` header)
- [x] **Cloudflare R2:** Configure 180-day object lifecycle auto-delete rule (`delete-after-180-days`)
- [x] **Cloudflare R2:** Generate R2 S3 API Access Key & Secret Key (`hospitality-r2-rw`)
- [x] **cPanel (RazorHost):** Create MySQL database (`hpglmsyz_hospitality`) and user (`hpglmsyz_hosp`) with ALL PRIVILEGES
- [x] **cPanel (RazorHost):** Create Python 3.11.18 app (`hosp_api` at `/home/hpglmsyz/hosp_api`, mounted at `rajasthanstays.in/hosp-api`)
- [x] **Environment:** Save credentials and generated Fernet key to `/api/.env`

## Phase 2: Database & Backend (`/api`)
- [x] Create MySQL schema (`schema.sql`, `supabase_schema.sql`, `init_db.py`)
- [x] Implement Flask app + `passenger_wsgi.py` + `requirements.txt` (`config.py`, `db.py`, `services.py`, `app.py`)
- [x] Implement `/t/{tag_slug}` dynamic NFC redirector
- [x] Implement R2 presigned `PUT` (60s) & `GET` (15m) endpoints (`boto3`)
- [x] Implement encrypted guest check-in CRUD + Police Register CSV/PDF export
- [x] Implement Orders API + Supabase `live_events` publisher + completion/archive deleter
- [x] Implement 4:00 AM daily cron sweep script (`cron_sweep.py`)
- [x] Implement Review Sentiment Gate API + WhatsApp/SMS JSON webhook trigger
- [x] Implement Agent Partner Portal API (`/api/partner/...`)

## Phase 3: Guest Mobile Web App (`/public_html`)
- [x] Build Menu & Table/Room Ordering page (`menu.html`)
- [x] Build Google Review Sentiment Gate page (`review.html`)
- [x] Build Digital Guest Check-In page (`checkin.html` with `html5-qrcode` + `browser-image-compression`)

## Phase 4: Admin, Hotel Dashboard & Partner Portal
- [x] Build Reception/Kitchen live dashboard (`dashboard.html` with Supabase Realtime + audio chime)
- [x] Build Police Inspection Register export view & 15-min R2 ID viewer
- [x] Build NFC tag mode switcher
- [x] Build `/partner` Agent Partner Portal (`partner.html`)

## Phase 5: Deployment & End-to-End Verification
- [x] Deploy `/api` to `/home/hpglmsyz/hosp_api` & `/public_html` to `/home/hpglmsyz/public_html/hosp`
- [x] Install Python requirements in `hosp_api` virtualenv & run `init_db.py` (13 SQL statements executed)
- [x] Add 4:00 AM daily cron job (`cron_sweep.py`) in cPanel
- [x] Detach `pkai.in` & `www.pkai.in` from old `pkai` static Worker and bind to `pkai-hosp-proxy` Worker
- [x] Verify end-to-end on `https://pkai.in` (`/api/health`, `/t/table-01`, `/api/tenants/royal-palace/menu`, `/api/partner/AGENT20`, `/api/reviews`, `/api/checkin/presign-upload` + live R2 CORS `PUT`, `/api/dashboard/royal-palace/state`)
- [x] Log final URLs and verification results in `docs/memory.md`
