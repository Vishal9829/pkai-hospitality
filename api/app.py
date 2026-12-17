import csv
import io
import json
import re
import uuid
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, Response, jsonify, redirect, request
from fpdf import FPDF

from config import Config
from db import execute, fetch_all, fetch_one
from services import (
    build_id_keys,
    decrypt_id,
    delete_live_event_by_ref,
    encrypt_id,
    presign_get_pair,
    presign_put_pair,
    push_live_event,
    trigger_whatsapp_webhook,
)

app = Flask(__name__)


def _require_staff(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = request.headers.get("X-Staff-Token") or request.args.get("token") or ""
        if not Config.STAFF_API_TOKEN or token != Config.STAFF_API_TOKEN:
            return jsonify({"error": "Unauthorized"}), 401
        return fn(*args, **kwargs)

    return wrapper


def _tenant_by_slug(slug: str):
    return fetch_one("SELECT * FROM tenants WHERE slug = %s AND status = 'active'", (slug,))


@app.route("/health")
@app.route("/api/health")
def health():
    db_ok = False
    try:
        row = fetch_one("SELECT 1 AS ok")
        db_ok = bool(row and row.get("ok") == 1)
    except Exception as exc:
        return jsonify({"status": "degraded", "db": False, "error": str(exc)}), 500
    return jsonify({
        "status": "ok",
        "db": db_ok,
        "r2_configured": bool(Config.R2_ACCESS_KEY_ID and Config.R2_SECRET_ACCESS_KEY),
        "supabase_configured": bool(Config.SUPABASE_URL and Config.SUPABASE_ANON_KEY),
    })


@app.route("/public-config")
@app.route("/api/public-config")
def public_config():
    return jsonify({
        "supabase_url": Config.SUPABASE_URL,
        "supabase_anon_key": Config.SUPABASE_ANON_KEY,
        "public_base_url": Config.PUBLIC_BASE_URL,
    })


@app.route("/t/<tag_slug>")
@app.route("/api/t/<tag_slug>")
def nfc_redirect(tag_slug: str):
    row = fetch_one(
        """
        SELECT n.mode, n.location_label, t.slug AS tenant_slug
        FROM nfc_tags n
        JOIN tenants t ON t.id = n.tenant_id
        WHERE n.tag_slug = %s AND t.status = 'active'
        """,
        (tag_slug,),
    )
    if not row:
        return jsonify({"error": "NFC tag not found"}), 404
    page_map = {
        "menu": "menu.html",
        "checkin": "checkin.html",
        "review": "review.html",
    }
    target = page_map.get(row["mode"], "menu.html")
    return redirect(f"/{target}?tenant={row['tenant_slug']}&loc={row['location_label']}", code=302)


@app.route("/tenants/<slug>/menu")
@app.route("/api/tenants/<slug>/menu")
def get_menu(slug: str):
    tenant = _tenant_by_slug(slug)
    if not tenant:
        return jsonify({"error": "Property not found"}), 404
    items = fetch_all(
        "SELECT id, category, name, description, price, is_available FROM menu_items WHERE tenant_id = %s AND is_available = 1 ORDER BY category, name",
        (tenant["id"],),
    )
    for item in items:
        item["price"] = float(item["price"])
    return jsonify({
        "tenant": {"id": tenant["id"], "slug": tenant["slug"], "name": tenant["name"]},
        "items": items,
    })


@app.route("/orders", methods=["POST"])
@app.route("/api/orders", methods=["POST"])
def create_order():
    data = request.get_json(silent=True) or {}
    tenant = _tenant_by_slug(data.get("tenant_slug", ""))
    if not tenant:
        return jsonify({"error": "Property not found"}), 404

    items = data.get("items") or []
    if not items:
        return jsonify({"error": "Order items required"}), 400

    location_label = (data.get("location_label") or "Table").strip()[:100]
    guest_phone = (data.get("guest_phone") or "").strip()[:30]
    payment_mode = (data.get("payment_mode") or "Pay at Counter / Room Bill").strip()[:64]

    # Recompute total from DB prices to prevent client tampering
    item_ids = [int(i["id"]) for i in items if "id" in i]
    if not item_ids:
        return jsonify({"error": "Invalid items"}), 400
    placeholders = ",".join(["%s"] * len(item_ids))
    db_items = fetch_all(
        f"SELECT id, name, price FROM menu_items WHERE tenant_id = %s AND id IN ({placeholders})",
        [tenant["id"], *item_ids],
    )
    price_map = {row["id"]: row for row in db_items}

    normalized = []
    total = 0.0
    for entry in items:
        mid = int(entry.get("id", 0))
        qty = max(1, int(entry.get("qty", 1)))
        if mid in price_map:
            unit = float(price_map[mid]["price"])
            total += unit * qty
            normalized.append({"id": mid, "name": price_map[mid]["name"], "qty": qty, "price": unit})

    if not normalized:
        return jsonify({"error": "No valid menu items"}), 400

    order_id = execute(
        """
        INSERT INTO orders (tenant_id, location_label, items_json, total_amount, payment_mode, guest_phone, status)
        VALUES (%s, %s, %s, %s, %s, %s, 'pending')
        """,
        (tenant["id"], location_label, json.dumps(normalized), round(total, 2), payment_mode, guest_phone),
    )
    push_live_event(
        tenant["id"],
        "order",
        order_id,
        {
            "order_id": order_id,
            "location": location_label,
            "total": round(total, 2),
            "payment_mode": payment_mode,
            "items": normalized,
        },
    )
    return jsonify({"order_id": order_id, "total_amount": round(total, 2), "status": "pending"}), 201


@app.route("/reviews", methods=["POST"])
@app.route("/api/reviews", methods=["POST"])
def submit_review():
    data = request.get_json(silent=True) or {}
    tenant = _tenant_by_slug(data.get("tenant_slug", ""))
    if not tenant:
        return jsonify({"error": "Property not found"}), 404

    rating = int(data.get("rating", 0))
    if rating < 1 or rating > 5:
        return jsonify({"error": "Rating must be 1 to 5"}), 400

    if rating >= 4:
        return jsonify({
            "action": "redirect",
            "google_review_url": tenant.get("google_review_url") or "https://www.google.com/maps",
        })

    comment = (data.get("comment") or "").strip()
    guest_contact = (data.get("guest_contact") or "").strip()[:100]
    fb_id = execute(
        "INSERT INTO review_feedback (tenant_id, rating, comment, guest_contact) VALUES (%s, %s, %s, %s)",
        (tenant["id"], rating, comment, guest_contact),
    )
    push_live_event(
        tenant["id"],
        "manager_alert",
        fb_id,
        {"rating": rating, "comment": comment, "guest_contact": guest_contact},
    )
    return jsonify({"action": "feedback_saved", "feedback_id": fb_id}), 201


DEFAULT_FLOORS = [
    {"floor": "1st Floor", "rooms": ["101", "102"]},
    {"floor": "2nd Floor", "rooms": ["201", "202", "203", "204", "205"]},
]


def _ensure_extra_columns():
    for ddl in (
        "ALTER TABLE tenants ADD COLUMN room_floors_json JSON NULL",
        "ALTER TABLE guest_logs ADD COLUMN guest_address TEXT",
        "ALTER TABLE guest_logs ADD COLUMN payment_status ENUM('pending','collected') NOT NULL DEFAULT 'pending'",
    ):
        try:
            execute(ddl)
        except Exception:
            pass


def _get_tenant_floors(tenant):
    raw = tenant.get("room_floors_json")
    if raw:
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else raw
            if isinstance(parsed, list) and parsed:
                return parsed
        except Exception:
            pass
    return DEFAULT_FLOORS


@app.route("/tenants/<slug>/rooms", methods=["GET"])
@app.route("/api/tenants/<slug>/rooms", methods=["GET"])
def get_tenant_rooms(slug: str):
    _ensure_extra_columns()
    tenant = _tenant_by_slug(slug)
    if not tenant:
        return jsonify({"error": "Property not found"}), 404
    floors = _get_tenant_floors(tenant)
    active_rows = fetch_all(
        "SELECT room_or_tag, payment_status FROM guest_logs WHERE tenant_id = %s AND status != 'checked_out' ORDER BY id DESC",
        (tenant["id"],),
    )
    occupied = {}
    for r in active_rows:
        rm = (r.get("room_or_tag") or "").strip()
        if rm and rm not in occupied:
            occupied[rm] = r.get("payment_status") or "pending"
    return jsonify({
        "tenant": {"id": tenant["id"], "slug": tenant["slug"], "name": tenant["name"]},
        "floors": floors,
        "occupied": occupied,
    })


@app.route("/dashboard/<slug>/rooms", methods=["POST"])
@app.route("/api/dashboard/<slug>/rooms", methods=["POST"])
@_require_staff
def save_tenant_rooms(slug: str):
    _ensure_extra_columns()
    tenant = _tenant_by_slug(slug)
    if not tenant:
        return jsonify({"error": "Property not found"}), 404
    data = request.get_json(silent=True) or {}
    floors = data.get("floors")
    if not isinstance(floors, list) or not floors:
        return jsonify({"error": "floors list is required"}), 400
    cleaned = []
    for item in floors:
        floor_name = str(item.get("floor") or "").strip()[:60]
        rooms = [str(r).strip()[:30] for r in (item.get("rooms") or []) if str(r).strip()]
        if floor_name and rooms:
            cleaned.append({"floor": floor_name, "rooms": rooms})
    if not cleaned:
        return jsonify({"error": "At least one floor with rooms is required"}), 400
    execute("UPDATE tenants SET room_floors_json = %s WHERE id = %s", (json.dumps(cleaned), tenant["id"]))
    return jsonify({"status": "saved", "floors": cleaned})


@app.route("/checkin/<int:checkin_id>/collect-payment", methods=["POST"])
@app.route("/api/checkin/<int:checkin_id>/collect-payment", methods=["POST"])
@_require_staff
def collect_checkin_payment(checkin_id: int):
    _ensure_extra_columns()
    row = fetch_one("SELECT id, tenant_id FROM guest_logs WHERE id = %s", (checkin_id,))
    if not row:
        return jsonify({"error": "Check-in not found"}), 404
    execute("UPDATE guest_logs SET payment_status = 'collected', status = 'verified' WHERE id = %s", (checkin_id,))
    return jsonify({"status": "collected", "checkin_id": checkin_id})


@app.route("/checkin/presign-upload", methods=["POST"])
@app.route("/api/checkin/presign-upload", methods=["POST"])
def checkin_presign_upload():
    data = request.get_json(silent=True) or {}
    tenant = _tenant_by_slug(data.get("tenant_slug", ""))
    if not tenant:
        return jsonify({"error": "Property not found"}), 404

    checkin_uuid = str(uuid.uuid4())
    front_key, back_key = build_id_keys(tenant["id"], checkin_uuid)
    urls = presign_put_pair(front_key, back_key, expires_in=60)
    urls["checkin_uuid"] = checkin_uuid
    return jsonify(urls)


@app.route("/checkin", methods=["POST"])
@app.route("/api/checkin", methods=["POST"])
def create_checkin():
    data = request.get_json(silent=True) or {}
    tenant = _tenant_by_slug(data.get("tenant_slug", ""))
    if not tenant:
        return jsonify({"error": "Property not found"}), 404

    checkin_uuid = (data.get("checkin_uuid") or "").strip()
    guest_name = (data.get("guest_name") or "").strip()[:150]
    guest_phone = (data.get("guest_phone") or "").strip()[:30]
    guest_address = (data.get("guest_address") or "").strip()[:500]
    id_number = re.sub(r"\s+", "", (data.get("id_number") or "").strip())
    room_or_tag = (data.get("room_or_tag") or "").strip()[:100]
    front_r2_key = (data.get("front_r2_key") or "").strip()[:255]
    back_r2_key = (data.get("back_r2_key") or "").strip()[:255]
    consent = bool(data.get("consent"))

    if not (checkin_uuid and guest_name and guest_phone and len(id_number) == 12 and id_number.isdigit() and front_r2_key and back_r2_key and consent):
        return jsonify({"error": "All fields, consent, 12-digit ID, and front/back uploads are required"}), 400

    consent_ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    encrypted = encrypt_id(id_number)

    _ensure_extra_columns()

    log_id = execute(
        """
        INSERT INTO guest_logs (checkin_uuid, tenant_id, room_or_tag, guest_name, guest_phone, guest_address, id_number_encrypted, consent_timestamp, front_r2_key, back_r2_key, payment_status, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', 'pending')
        """,
        (checkin_uuid, tenant["id"], room_or_tag, guest_name, guest_phone, guest_address, encrypted, consent_ts, front_r2_key, back_r2_key),
    )
    push_live_event(
        tenant["id"],
        "checkin",
        log_id,
        {"checkin_id": log_id, "guest_name": guest_name, "guest_phone": guest_phone, "room_or_tag": room_or_tag},
    )
    return jsonify({"checkin_id": log_id, "checkin_uuid": checkin_uuid, "status": "pending"}), 201


@app.route("/dashboard/<slug>/state")
@app.route("/api/dashboard/<slug>/state")
@_require_staff
def dashboard_state(slug: str):
    tenant = _tenant_by_slug(slug)
    if not tenant:
        return jsonify({"error": "Property not found"}), 404

    orders = fetch_all(
        "SELECT id, location_label, items_json, total_amount, payment_mode, guest_phone, status, created_at FROM orders WHERE tenant_id = %s ORDER BY id DESC LIMIT 50",
        (tenant["id"],),
    )
    for o in orders:
        o["total_amount"] = float(o["total_amount"])
        if isinstance(o["items_json"], str):
            o["items_json"] = json.loads(o["items_json"])
        o["created_at"] = str(o["created_at"])

    _ensure_extra_columns()

    checkins = fetch_all(
        "SELECT id, checkin_uuid, room_or_tag, guest_name, guest_phone, guest_address, payment_status, consent_timestamp, status, created_at FROM guest_logs WHERE tenant_id = %s ORDER BY id DESC LIMIT 50",
        (tenant["id"],),
    )
    for c in checkins:
        c["consent_timestamp"] = str(c["consent_timestamp"])
        c["created_at"] = str(c["created_at"])

    tags = fetch_all("SELECT id, tag_slug, mode, location_label FROM nfc_tags WHERE tenant_id = %s ORDER BY id", (tenant["id"],))
    menu = fetch_all("SELECT id, category, name, price, is_available FROM menu_items WHERE tenant_id = %s ORDER BY category, name", (tenant["id"],))
    for m in menu:
        m["price"] = float(m["price"])

    reviews = fetch_all(
        "SELECT id, rating, comment, guest_contact, created_at FROM review_feedback WHERE tenant_id = %s ORDER BY id DESC LIMIT 20",
        (tenant["id"],),
    )
    for r in reviews:
        r["created_at"] = str(r["created_at"])

    return jsonify({
        "tenant": {"id": tenant["id"], "slug": tenant["slug"], "name": tenant["name"]},
        "floors": _get_tenant_floors(tenant),
        "orders": orders,
        "checkins": checkins,
        "nfc_tags": tags,
        "menu_items": menu,
        "reviews": reviews,
    })


@app.route("/events/<event_type>/<int:ref_id>/complete", methods=["POST"])
@app.route("/api/events/<event_type>/<int:ref_id>/complete", methods=["POST"])
@_require_staff
def complete_event(event_type: str, ref_id: int):
    tenant_id = None
    guest_phone = ""

    if event_type == "order":
        row = fetch_one("SELECT tenant_id, guest_phone FROM orders WHERE id = %s", (ref_id,))
        if not row:
            return jsonify({"error": "Order not found"}), 404
        execute("UPDATE orders SET status = 'completed' WHERE id = %s", (ref_id,))
        tenant_id = row["tenant_id"]
        guest_phone = row.get("guest_phone") or ""
    elif event_type == "checkin":
        row = fetch_one("SELECT tenant_id, guest_phone FROM guest_logs WHERE id = %s", (ref_id,))
        if not row:
            return jsonify({"error": "Check-in not found"}), 404
        execute("UPDATE guest_logs SET status = 'verified' WHERE id = %s", (ref_id,))
        tenant_id = row["tenant_id"]
        guest_phone = row.get("guest_phone") or ""
    else:
        return jsonify({"error": "Unsupported event_type"}), 400

    deleted = delete_live_event_by_ref(event_type, ref_id)

    # Trigger WhatsApp/SMS review webhook if configured
    webhook_sent = False
    if tenant_id and guest_phone:
        tenant = fetch_one("SELECT slug, name, whatsapp_webhook_url FROM tenants WHERE id = %s", (tenant_id,))
        if tenant and tenant.get("whatsapp_webhook_url"):
            webhook_sent = trigger_whatsapp_webhook(
                tenant["whatsapp_webhook_url"],
                {
                    "event": f"{event_type}_completed",
                    "tenant_slug": tenant["slug"],
                    "tenant_name": tenant["name"],
                    "guest_phone": guest_phone,
                    "review_url": f"{Config.PUBLIC_BASE_URL}/review.html?tenant={tenant['slug']}",
                },
            )

    return jsonify({"status": "completed", "supabase_deleted": deleted, "webhook_sent": webhook_sent})


@app.route("/checkin/<int:checkin_id>/id-urls")
@app.route("/api/checkin/<int:checkin_id>/id-urls")
@_require_staff
def get_checkin_id_urls(checkin_id: int):
    row = fetch_one("SELECT * FROM guest_logs WHERE id = %s", (checkin_id,))
    if not row:
        return jsonify({"error": "Guest log not found"}), 404
    urls = presign_get_pair(row["front_r2_key"], row["back_r2_key"], expires_in=900)
    try:
        urls["id_number"] = decrypt_id(row["id_number_encrypted"])
    except Exception:
        urls["id_number"] = "DECRYPT_ERROR"
    urls["guest_name"] = row["guest_name"]
    return jsonify(urls)


@app.route("/dashboard/<slug>/export")
@app.route("/api/dashboard/<slug>/export")
@_require_staff
def export_police_register(slug: str):
    tenant = _tenant_by_slug(slug)
    if not tenant:
        return jsonify({"error": "Property not found"}), 404

    fmt = (request.args.get("format") or "csv").lower()
    rows = fetch_all(
        "SELECT id, checkin_uuid, room_or_tag, guest_name, guest_phone, id_number_encrypted, consent_timestamp, status, created_at FROM guest_logs WHERE tenant_id = %s ORDER BY id DESC",
        (tenant["id"],),
    )

    decrypted_rows = []
    for r in rows:
        try:
            plain_id = decrypt_id(r["id_number_encrypted"])
        except Exception:
            plain_id = "ERR"
        decrypted_rows.append({
            "id": r["id"],
            "checkin_uuid": r["checkin_uuid"],
            "room_or_tag": r["room_or_tag"] or "",
            "guest_name": r["guest_name"],
            "guest_phone": r["guest_phone"],
            "id_number": plain_id,
            "consent_timestamp": str(r["consent_timestamp"]),
            "status": r["status"],
            "created_at": str(r["created_at"]),
        })

    if fmt == "pdf":
        pdf = FPDF(orientation="L", unit="mm", format="A4")
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 10, f"Police Inspection Register - {tenant['name']}", ln=True)
        pdf.set_font("Helvetica", "B", 9)
        headers = ["ID", "Room/Tag", "Guest Name", "Phone", "12-Digit ID", "Consent UTC", "Status"]
        widths = [12, 28, 52, 34, 38, 46, 25]
        for h, w in zip(headers, widths):
            pdf.cell(w, 8, h, border=1)
        pdf.ln()
        pdf.set_font("Helvetica", "", 8)
        for item in decrypted_rows:
            vals = [
                str(item["id"]),
                item["room_or_tag"][:16],
                item["guest_name"][:28],
                item["guest_phone"][:18],
                item["id_number"],
                item["consent_timestamp"],
                item["status"],
            ]
            for v, w in zip(vals, widths):
                pdf.cell(w, 7, v, border=1)
            pdf.ln()
        pdf_bytes = bytes(pdf.output())
        return Response(
            pdf_bytes,
            mimetype="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=police_register_{slug}.pdf"},
        )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Checkin UUID", "Room/Tag", "Guest Name", "Phone", "12-Digit ID", "Consent Timestamp (UTC)", "Status", "Created At"])
    for item in decrypted_rows:
        writer.writerow([
            item["id"],
            item["checkin_uuid"],
            item["room_or_tag"],
            item["guest_name"],
            item["guest_phone"],
            item["id_number"],
            item["consent_timestamp"],
            item["status"],
            item["created_at"],
        ])
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=police_register_{slug}.csv"},
    )


@app.route("/dashboard/<slug>/nfc-tags/<int:tag_id>", methods=["PATCH"])
@app.route("/api/dashboard/<slug>/nfc-tags/<int:tag_id>", methods=["PATCH"])
@_require_staff
def update_nfc_tag(slug: str, tag_id: int):
    tenant = _tenant_by_slug(slug)
    if not tenant:
        return jsonify({"error": "Property not found"}), 404
    data = request.get_json(silent=True) or {}
    mode = data.get("mode")
    if mode not in ("menu", "checkin", "review"):
        return jsonify({"error": "Invalid mode"}), 400
    execute("UPDATE nfc_tags SET mode = %s WHERE id = %s AND tenant_id = %s", (mode, tag_id, tenant["id"]))
    return jsonify({"id": tag_id, "mode": mode})


@app.route("/dashboard/<slug>/menu", methods=["POST"])
@app.route("/api/dashboard/<slug>/menu", methods=["POST"])
@_require_staff
def add_menu_item(slug: str):
    tenant = _tenant_by_slug(slug)
    if not tenant:
        return jsonify({"error": "Property not found"}), 404
    data = request.get_json(silent=True) or {}
    category = (data.get("category") or "Mains").strip()[:80]
    name = (data.get("name") or "").strip()[:150]
    description = (data.get("description") or "").strip()
    price = float(data.get("price") or 0)
    if not name or price <= 0:
        return jsonify({"error": "Valid name and price required"}), 400
    item_id = execute(
        "INSERT INTO menu_items (tenant_id, category, name, description, price, is_available) VALUES (%s, %s, %s, %s, %s, 1)",
        (tenant["id"], category, name, description, round(price, 2)),
    )
    return jsonify({"id": item_id, "name": name, "price": round(price, 2)}), 201


@app.route("/partner/<referral_code>")
@app.route("/api/partner/<referral_code>")
def partner_portal(referral_code: str):
    agent = fetch_one("SELECT id, name, email, referral_code, commission_rate, created_at FROM agents WHERE referral_code = %s", (referral_code,))
    if not agent:
        return jsonify({"error": "Partner not found"}), 404

    agent["commission_rate"] = float(agent["commission_rate"])
    agent["created_at"] = str(agent["created_at"])

    properties = fetch_all(
        "SELECT id, slug, name, plan_amount, renewal_date, status FROM tenants WHERE agent_id = %s ORDER BY id DESC",
        (agent["id"],),
    )
    for p in properties:
        p["plan_amount"] = float(p["plan_amount"])
        p["renewal_date"] = str(p["renewal_date"]) if p["renewal_date"] else None

    commissions = fetch_all(
        """
        SELECT c.id, c.commission_type, c.amount, c.status, c.due_date, c.paid_at, t.name AS tenant_name
        FROM commissions c
        JOIN tenants t ON t.id = c.tenant_id
        WHERE c.agent_id = %s
        ORDER BY c.id DESC
        """,
        (agent["id"],),
    )
    total_earned = 0.0
    pending_payout = 0.0
    for c in commissions:
        c["amount"] = float(c["amount"])
        c["due_date"] = str(c["due_date"])
        c["paid_at"] = str(c["paid_at"]) if c["paid_at"] else None
        if c["status"] == "paid":
            total_earned += c["amount"]
        else:
            pending_payout += c["amount"]

    return jsonify({
        "agent": agent,
        "summary": {
            "active_properties": sum(1 for p in properties if p["status"] == "active"),
            "total_earned": round(total_earned, 2),
            "pending_payout": round(pending_payout, 2),
            "recurring_rate_pct": agent["commission_rate"],
        },
        "properties": properties,
        "commissions": commissions,
    })
