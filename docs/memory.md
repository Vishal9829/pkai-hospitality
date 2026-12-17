# Project Memory Log

## Current State
- **Active Phase:** Phase 5 completed — Live on `https://pkai.in`!
- **Workspace:** `D:\VISHAL PROJECTS\hospitality`
- **Remaining User Action:** Add `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `SUPABASE_SERVICE_KEY` to `/home/hpglmsyz/hosp_api/.env` (and run `api/supabase_schema.sql` in Supabase SQL Editor) to enable live WebSocket chime alerts on the staff dashboard.

## Live URLs & Endpoints
- **Home:** `https://pkai.in/`
- **API Health:** `https://pkai.in/api/health` (verified `200 OK`, `db: true`, `r2_configured: true`)
- **NFC Demo (Menu):** `https://pkai.in/t/table-01` -> `https://pkai.in/menu.html?tenant=royal-palace&loc=Table%2001`
- **NFC Demo (Check-In):** `https://pkai.in/t/room-204` -> `https://pkai.in/checkin.html?tenant=royal-palace&loc=Room%20204`
- **NFC Demo (Review):** `https://pkai.in/t/desk-rev` -> `https://pkai.in/review.html?tenant=royal-palace&loc=Reception%20Desk`
- **Staff Dashboard:** `https://pkai.in/dashboard.html?tenant=royal-palace` (Staff Token stored in `/api/.env`)
- **Agent Partner Portal:** `https://pkai.in/partner?code=AGENT20`

## Infrastructure & Isolation Notes
- **Deployment Method:** Direct browser upload via cPanel (`https://server.dnspark.in:2083/`, user `hpglmsyz`) and Cloudflare Workers & Pages (`https://dash.cloudflare.com/c9e9fd55217e5e15f3faed2829a66293/workers-and-pages`) — not GitHub auto-deploy.
- **cPanel (RazorHost, user `hpglmsyz`):** Primary domain `rajasthanstays.in` and its existing `/api`, WordPress, and databases (`hpglmsyz_wp402`, `hpglmsyz_crm`, `hpglmsyz_gstpos`) were left 100% untouched.
- **Hospitality Backend:** `/home/hpglmsyz/hosp_api` (Python 3.11.18 app `hosp_api`, mounted at `rajasthanstays.in/hosp-api`).
- **Hospitality Frontend:** `/home/hpglmsyz/public_html/hosp`.
- **Cloudflare Worker Proxy (`pkai-hosp-proxy`):** Bound to `pkai.in` and `www.pkai.in`, routing `/api/*` and `/t/*` to `hosp-api` and `/*` to `/hosp/*` cleanly.
- **MySQL:** Database `hpglmsyz_hospitality`, user `hpglmsyz_hosp` (credentials in `/api/.env`).
- **Cloudflare R2:** Bucket `guest-ids-private`, CORS configured for `https://pkai.in` & `https://www.pkai.in`, 180-day auto-delete rule (`delete-after-180-days`), verified live browser `PUT` (`200 OK`).
- **Daily Cron:** `0 4 * * * /home/hpglmsyz/virtualenv/hosp_api/3.11/bin/python /home/hpglmsyz/hosp_api/cron_sweep.py >/dev/null 2>&1`

## Bugs & Fixes
- cPanel addon domain limit is 0 and `rajasthanstays.in` DNS is external -> isolated Hospitality under `rajasthanstays.in/hosp-api` + `/public_html/hosp` and routed `pkai.in` & `www.pkai.in` via Cloudflare Worker `pkai-hosp-proxy`.
- Initial R2 API token defaulted to read-only -> created `hospitality-r2-rw` with `Object Read & Write`.
