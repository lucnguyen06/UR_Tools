"""Pure-Python OTP flash verification service."""
from __future__ import annotations

import base64
import json
import logging
import uuid

import requests
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_public_key

from core.translator import tr

BASE_URL = "https://www.nothingsvn.vercel.app"

SERVER_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA1IcYmnxfi0YXpsFHkY3O
swu5O8Kn9Olpoyt6DQAEyjZAeJ4OKs7rOq7BRLXcf70fu5l8p+xuIjwhwRc4Dzge
RFZjFMG31Z5ZWBlfuJdQsdkbbr6wXGO8YipDQMRxviKa8JhAsU2Vm53CKhV8jCFd
ZyFVWScX18RHXCCqJfpqJHT0rCnVNAwDm9EI60gDjvLAVpo2MJUwTByLacwfdILN
6MEe/DCNuHSNOEKV6WyF6LiaWMdZmVxSxw+9r1b5HjPLZhBCOW3Ee4ISf0eq6fUl
uFi7/LGbVUykIHYp6UbosmHA7u6zr1hyPLdjcITim7xspCl3h5OY2P2Bhu2Gfoqr
MwIDAQAB
-----END PUBLIC KEY-----"""


def generate_session_code(serial: str, codename: str) -> str:
    random_str = uuid.uuid4().hex[:8].upper()
    return f"{serial}-{codename}-{random_str}"


def init_flash_session(session_code: str, serial: str, codename: str) -> dict[str, object]:
    try:
        res = requests.post(
            f"{BASE_URL}/api/auth/flash-session",
            json={
                "sessionCode": session_code,
                "serial": serial,
                "deviceName": codename,
            },
            timeout=10,
        )
        data = res.json()
        if data.get("success"):
            return {"ok": True, "error": ""}
        return {
            "ok": False,
            "error": tr("Error: {0}").format(data.get("error") or tr("Unknown")),
        }
    except Exception as exc:
        return {"ok": False, "error": tr("Server connection error: {0}").format(exc)}


def encrypt_payload(payload_dict: dict[str, object]) -> str | None:
    try:
        public_key = load_pem_public_key(SERVER_PUBLIC_KEY.encode("utf8"))
        payload_str = json.dumps(payload_dict)
        encrypted = public_key.encrypt(
            payload_str.encode("utf8"),
            padding.OAEP(
                mgf=padding.MGF1(algorithm=hashes.SHA256()),
                algorithm=hashes.SHA256(),
                label=None,
            ),
        )
        return base64.b64encode(encrypted).decode("utf8")
    except Exception as exc:
        logging.error("Payload encryption failed: %s", exc)
        return None


def verify_otp(session_code: str, otp_code: str, serial: str, codename: str) -> dict[str, object]:
    otp_clean = (otp_code or "").strip().replace("-", "")
    if not otp_clean:
        return {"ok": False, "locked": False, "error": tr("Please enter the OTP code.")}

    encrypted_payload = encrypt_payload({
        "sessionCode": session_code,
        "otpCode": otp_clean,
        "serial": serial,
        "codename": codename,
    })
    if not encrypted_payload:
        return {
            "ok": False,
            "locked": False,
            "error": tr("Data encryption error. Please contact Admin."),
        }

    try:
        res = requests.post(
            f"{BASE_URL}/api/auth/otp-flash",
            json={"action": "verify", "encryptedPayload": encrypted_payload},
            timeout=15,
        )
        data = res.json()
        if data.get("success"):
            return {"ok": True, "locked": False, "error": ""}
        err = str(data.get("error") or tr("Verification failed"))
        locked = ("hết hạn" in err.lower()) or ("hủy" in err.lower())
        return {"ok": False, "locked": locked, "error": err}
    except Exception as exc:
        return {"ok": False, "locked": False, "error": tr("Network error: {0}").format(exc)}
