from datetime import datetime, timezone
import boto3
from botocore.config import Config as BotoConfig
from cryptography.fernet import Fernet
import requests
from config import Config


def _get_fernet() -> Fernet:
    if not Config.FERNET_KEY:
        raise RuntimeError("FERNET_KEY is not configured")
    return Fernet(Config.FERNET_KEY.encode("utf-8"))


def encrypt_id(plain_id: str) -> str:
    return _get_fernet().encrypt(plain_id.encode("utf-8")).decode("utf-8")


def decrypt_id(token: str) -> str:
    return _get_fernet().decrypt(token.encode("utf-8")).decode("utf-8")


def get_r2_client():
    return boto3.client(
        "s3",
        endpoint_url=Config.R2_ENDPOINT_URL,
        aws_access_key_id=Config.R2_ACCESS_KEY_ID,
        aws_secret_access_key=Config.R2_SECRET_ACCESS_KEY,
        region_name="auto",
        config=BotoConfig(signature_version="s3v4"),
    )


def build_id_keys(hotel_id: int, checkin_uuid: str) -> tuple[str, str]:
    ym = datetime.now(timezone.utc).strftime("%Y-%m")
    prefix = f"{hotel_id}/{ym}/{checkin_uuid}"
    return f"{prefix}_front.jpg", f"{prefix}_back.jpg"


def presign_put_pair(front_key: str, back_key: str, expires_in: int = 60) -> dict:
    client = get_r2_client()
    params_front = {
        "Bucket": Config.R2_BUCKET,
        "Key": front_key,
        "ContentType": "image/jpeg",
    }
    params_back = {
        "Bucket": Config.R2_BUCKET,
        "Key": back_key,
        "ContentType": "image/jpeg",
    }
    return {
        "front_put_url": client.generate_presigned_url("put_object", Params=params_front, ExpiresIn=expires_in),
        "back_put_url": client.generate_presigned_url("put_object", Params=params_back, ExpiresIn=expires_in),
        "front_key": front_key,
        "back_key": back_key,
        "expires_in": expires_in,
    }


def presign_get_pair(front_key: str, back_key: str, expires_in: int = 900) -> dict:
    client = get_r2_client()
    return {
        "front_get_url": client.generate_presigned_url(
            "get_object", Params={"Bucket": Config.R2_BUCKET, "Key": front_key}, ExpiresIn=expires_in
        ),
        "back_get_url": client.generate_presigned_url(
            "get_object", Params={"Bucket": Config.R2_BUCKET, "Key": back_key}, ExpiresIn=expires_in
        ),
        "expires_in": expires_in,
    }


def _supabase_headers() -> dict:
    key = Config.SUPABASE_SERVICE_KEY or Config.SUPABASE_ANON_KEY
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }


def push_live_event(tenant_id: int, event_type: str, ref_id: int, payload: dict):
    if not Config.SUPABASE_URL or not (Config.SUPABASE_SERVICE_KEY or Config.SUPABASE_ANON_KEY):
        return None
    url = f"{Config.SUPABASE_URL}/rest/v1/live_events"
    try:
        resp = requests.post(
            url,
            headers=_supabase_headers(),
            json={
                "tenant_id": tenant_id,
                "event_type": event_type,
                "ref_id": ref_id,
                "payload": payload,
            },
            timeout=4,
        )
        if resp.ok:
            data = resp.json()
            return data[0]["id"] if isinstance(data, list) and data else None
    except Exception:
        pass
    return None


def delete_live_event_by_ref(event_type: str, ref_id: int):
    if not Config.SUPABASE_URL or not (Config.SUPABASE_SERVICE_KEY or Config.SUPABASE_ANON_KEY):
        return False
    url = f"{Config.SUPABASE_URL}/rest/v1/live_events"
    try:
        resp = requests.delete(
            url,
            headers=_supabase_headers(),
            params={"event_type": f"eq.{event_type}", "ref_id": f"eq.{ref_id}"},
            timeout=4,
        )
        return resp.ok
    except Exception:
        return False


def trigger_whatsapp_webhook(webhook_url: str, payload: dict) -> bool:
    if not webhook_url:
        return False
    try:
        resp = requests.post(webhook_url, json=payload, timeout=3)
        return resp.ok
    except Exception:
        return False
