# Product Requirements Document (PRD) — Hospitality SaaS

## 1. Product Overview
A multi-tenant Hospitality SaaS platform for hotels, resorts, and restaurants featuring:
1. **Dynamic NFC Table/Room Routing**
2. **Table/Room Food Ordering**
3. **Google Review Sentiment Gating**
4. **Digital Guest ID Check-In**
5. **20% Recurring Agent Partner Portal**

## 2. User Personas & Flows

### A. Guest (Mobile Web, No App Install)
1. **NFC / QR Tap (`/t/{tag_slug}`):**
   - Guest taps an NFC sticker or scans a QR code on a table or room.
   - System dynamically resolves `tag_slug` -> `(tenant_id, mode, location_label)` from MySQL.
   - Redirects to `menu`, `checkin`, or `review` without replacing physical stickers.
2. **Table/Room Food Ordering (`/menu/{tenant_slug}?loc={location}`):**
   - Guest browses categorized menu items with prices and availability.
   - Submits order (default payment mode: `"Pay at Counter / Add to Room Bill"`).
   - Order is persisted to MySQL and pushed to Supabase `live_events` for instant reception/kitchen alert.
3. **Google Review Sentiment Gating (`/review/{tenant_slug}`):**
   - Guest selects a 1–5 star rating first.
   - **4–5 Stars:** Redirects directly to the property's Google Business Profile review URL.
   - **1–3 Stars:** Opens a private internal feedback form; submission alerts the hotel manager immediately (via dashboard/webhook) and keeps negative feedback off Google.
   - **Automated Follow-Up:** Lightweight JSON webhook (compatible with Gupshup/Wati/Twilio) triggered on order completion or checkout for "Thank You + Review" WhatsApp/SMS messages.
4. **Digital Guest Check-In (`/checkin/{tenant_slug}`):**
   - Guest scans ID QR code (`html5-qrcode` in-browser) or enters details manually (name, phone, full 12-digit ID number, consent checkbox).
   - Guest captures front and back ID photos.
   - Browser compresses each photo to ~150 KB JPEG (`browser-image-compression`, max 1000px width, 0.7 quality).
   - Browser requests 60-second presigned `PUT` URLs from `/api` and uploads directly to Cloudflare R2.
   - Full 12-digit ID number is encrypted at rest (`cryptography.fernet`) in cPanel MySQL alongside the consent timestamp and R2 object keys.

### B. Hotel Staff (Reception & Kitchen Dashboard)
1. **Live Orders & Check-Ins (`/dashboard/{tenant_slug}`):**
   - Subscribed to Supabase Realtime (`live_events`) with an audio chime on new events.
   - Staff marks order/check-in complete -> `/api` archives/updates status in cPanel MySQL and immediately deletes the row from Supabase.
2. **Police Inspection Register & ID Viewer:**
   - View guest logs with 15-minute presigned `GET` URLs for front/back ID photos.
   - 1-click **Police Inspection Register Export (CSV & PDF)**.
3. **NFC Tag & Menu Management:**
   - Switch NFC tag modes (`menu`, `checkin`, `review`) dynamically.
   - Manage menu items and Google Business Profile review link.

### C. Agent Partner (`/partner`)
- Tracks agent referrals, upfront setup fee split, active properties, renewal dates, and **20% recurring renewal commissions**.

## 3. Non-Goals (v1)
- Online payment gateway integration (defaulting to Pay at Counter / Room Bill).
- ID number masking (full 12-digit ID stored encrypted at rest for v1 compliance).
- Native mobile apps (mobile-first static HTML/CSS/JS only).
