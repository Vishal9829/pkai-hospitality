# Architecture & Technical Design

## 1. Hybrid Architecture Overview
- **Static Frontend (`/public_html`):** Mobile-first HTML/CSS/JS served directly by Apache/LiteSpeed on cPanel. Zero build step required.
- **Backend API (`/api`):** Python 3.11.15 (Flask via Passenger WSGI) on cPanel RazorHost Shared Hosting. Ultra-lightweight request handling; no heavy media processing or persistent WebSockets on cPanel.
- **Primary Database (cPanel MySQL):** Permanent source of truth for tenants, NFC tags, menus, orders, encrypted guest logs, agents, and commissions.
- **Realtime Queue (Supabase Free Tier):** Strictly a temporary `live_events` table for WebSocket push alerts to reception/kitchen dashboards. Rows are deleted immediately upon staff completion, with a 4:00 AM daily cPanel cron sweep for any unarchived rows >24 hours old.
- **Object Storage (Cloudflare R2 Private Bucket):** Stores guest ID front/back JPEGs. Never routed through cPanel.

## 2. Data Flows

### A. Direct-to-R2 ID Upload & Viewing
1. Browser compresses front & back images using `browser-image-compression` (`maxSizeMB: 0.15`, `maxWidthOrHeight: 1000`, `initialQuality: 0.7`, `fileType: 'image/jpeg'`).
2. Frontend calls `POST /api/checkin/presign-upload` with `tenant_slug` and `checkin_id`.
3. `/api` generates two 60-second S3-compatible presigned `PUT` URLs via `boto3` (`ContentType: 'image/jpeg'`) for keys:
   - `{hotel_id}/{YYYY-MM}/{checkin_id}_front.jpg`
   - `{hotel_id}/{YYYY-MM}/{checkin_id}_back.jpg`
4. Browser `PUT`s both JPEGs directly to Cloudflare R2.
5. Frontend submits check-in metadata + R2 keys to `POST /api/checkin`.
6. `/api` encrypts the 12-digit ID with `cryptography.fernet`, saves to MySQL `guest_logs`, and inserts a notification event into Supabase `live_events`.
7. Dashboard views IDs via `GET /api/checkin/{id}/id-urls`, which returns 15-minute presigned `GET` URLs.

### B. Supabase Realtime Lifecycle
1. New order or check-in -> `/api` inserts row into Supabase `live_events` (`tenant_id`, `event_type`, `ref_id`, `payload`, `created_at`).
2. Hotel dashboard (`supabase-js` Realtime subscription filtered by `tenant_id`) plays audio chime and renders card.
3. Staff clicks "Complete" -> `POST /api/events/{event_id}/complete` updates MySQL status and issues `DELETE` to Supabase `live_events`.
4. Daily cron (`0 4 * * *`) runs `/api/cron_sweep.py` to archive any `live_events` older than 24h to MySQL and delete them from Supabase.

## 3. MySQL Schema

```sql
CREATE TABLE tenants (
  id INT AUTO_INCREMENT PRIMARY KEY,
  slug VARCHAR(64) NOT NULL UNIQUE,
  name VARCHAR(150) NOT NULL,
  google_review_url VARCHAR(500),
  whatsapp_webhook_url VARCHAR(500),
  agent_id INT NULL,
  plan_amount DECIMAL(10,2) DEFAULT 0.00,
  renewal_date DATE NULL,
  status ENUM('active','suspended') DEFAULT 'active',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE nfc_tags (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tenant_id INT NOT NULL,
  tag_slug VARCHAR(64) NOT NULL UNIQUE,
  mode ENUM('menu','checkin','review') NOT NULL DEFAULT 'menu',
  location_label VARCHAR(100) NOT NULL,
  FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
);

CREATE TABLE menu_items (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tenant_id INT NOT NULL,
  category VARCHAR(80) NOT NULL,
  name VARCHAR(150) NOT NULL,
  description TEXT,
  price DECIMAL(10,2) NOT NULL,
  is_available BOOLEAN DEFAULT TRUE,
  FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
);

CREATE TABLE orders (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tenant_id INT NOT NULL,
  location_label VARCHAR(100) NOT NULL,
  items_json JSON NOT NULL,
  total_amount DECIMAL(10,2) NOT NULL,
  payment_mode VARCHAR(64) DEFAULT 'Pay at Counter / Room Bill',
  guest_phone VARCHAR(30),
  status ENUM('pending','completed','cancelled') DEFAULT 'pending',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
);

CREATE TABLE guest_logs (
  id INT AUTO_INCREMENT PRIMARY KEY,
  checkin_uuid VARCHAR(36) NOT NULL UNIQUE,
  tenant_id INT NOT NULL,
  room_or_tag VARCHAR(100),
  guest_name VARCHAR(150) NOT NULL,
  guest_phone VARCHAR(30) NOT NULL,
  id_number_encrypted TEXT NOT NULL,
  consent_timestamp DATETIME NOT NULL,
  front_r2_key VARCHAR(255) NOT NULL,
  back_r2_key VARCHAR(255) NOT NULL,
  status ENUM('pending','verified','checked_out') DEFAULT 'pending',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
);

CREATE TABLE review_feedback (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tenant_id INT NOT NULL,
  rating TINYINT NOT NULL,
  comment TEXT,
  guest_contact VARCHAR(100),
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
);

CREATE TABLE agents (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(150) NOT NULL,
  email VARCHAR(150) NOT NULL UNIQUE,
  referral_code VARCHAR(32) NOT NULL UNIQUE,
  commission_rate DECIMAL(5,2) DEFAULT 20.00,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE commissions (
  id INT AUTO_INCREMENT PRIMARY KEY,
  agent_id INT NOT NULL,
  tenant_id INT NOT NULL,
  commission_type ENUM('upfront','renewal') NOT NULL,
  amount DECIMAL(10,2) NOT NULL,
  status ENUM('pending','paid') DEFAULT 'pending',
  due_date DATE NOT NULL,
  paid_at DATETIME NULL,
  FOREIGN KEY (agent_id) REFERENCES agents(id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
);
```

## 4. API Contracts (`/api`)
- `GET /api/health` — Health check (DB + config status).
- `GET /t/{tag_slug}` — Dynamic NFC redirector (`302` to `/menu/...`, `/checkin/...`, or `/review/...`).
- `GET /api/tenants/{slug}/menu` — Public menu items + tenant metadata.
- `POST /api/orders` — Create order in MySQL + push to Supabase `live_events`.
- `POST /api/reviews` — Log 1–3 star private feedback or return Google review redirect URL for 4–5 stars.
- `POST /api/checkin/presign-upload` — Generate 60s R2 `PUT` presigned URLs (`image/jpeg`).
- `POST /api/checkin` — Encrypt 12-digit ID (`Fernet`), save `guest_logs` to MySQL, push to Supabase `live_events`.
- `GET /api/dashboard/{slug}/events` — Fetch pending orders/check-ins + staff auth.
- `POST /api/events/{id}/complete` — Mark complete in MySQL, delete from Supabase `live_events`, optionally trigger WhatsApp/SMS webhook.
- `GET /api/checkin/{id}/id-urls` — Generate 15-minute R2 `GET` presigned URLs for front/back IDs.
- `GET /api/dashboard/{slug}/export?format=csv|pdf` — Police Inspection Register export.
- `GET /api/partner/{referral_code}` — Agent Partner Portal metrics, properties, and 20% recurring commissions.
