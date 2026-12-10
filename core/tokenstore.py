"""Mã hoá ``token.pickle`` của Google Drive thành ``token.enc`` nhúng kèm app.

``token.pickle`` chứa refresh token nên không phát hành nguyên bản. Module này
mã hoá bằng Fernet với khoá dẫn xuất từ secret nhúng trong app, giải mã trong
bộ nhớ khi cần — không ghi plaintext ra đĩa.

Tạo file mã hoá (chạy một lần trên máy build hoặc đăng nhập OAuth trực tiếp):

    python -m core.tokenstore login client_secret.json token.enc
    python -m core.tokenstore encrypt token.pickle
    python -m core.tokenstore encrypt token.pickle dist/token.enc
    python -m core.tokenstore info

File ``token.enc`` được ``build.py`` nhúng thẳng vào app (``--add-data``), nằm
trong ``_MEIPASS`` khi chạy bản đóng gói; khi chạy source thì lấy trong thư mục
project. Nếu có ``token.enc`` cạnh file .exe thì file đó được ưu tiên (để thay
token mà không cần build lại). ``token.pickle`` vẫn đọc được nhưng chỉ để tương
thích.

Lưu ý: khoá nằm trong app nên đây là lớp che giấu, không phải bảo mật tuyệt đối
— ai dịch ngược được binary vẫn lấy được khoá.
"""
import base64
import hashlib
import html
import http.server
import json
import os
import secrets
import sys
import time
import urllib.parse
import webbrowser

from core.translator import tr

MAGIC = b"NTFTOKEN1\n"
SALT = b"NTFlashTool::gdrive::token::v1"
ITERATIONS = 180_000
ENCRYPTED_NAME = "token.enc"
PLAIN_NAME = "token.pickle"
DEFAULT_CLIENT_SECRET_NAME = "client_secret.json"
DEFAULT_DRIVE_SCOPES = ("https://www.googleapis.com/auth/drive.readonly",)
DEFAULT_AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"

# Secret nhúng, tách đoạn cho bớt lộ khi quét chuỗi thô.
_SECRET_PARTS = ("ntft-7c41a9e2", "::gdrive::", "0b6d5f83c1ea", "::v1")

_CACHE = {}


class TokenError(Exception):
    """Không đọc/giải mã được token."""


def _fernet():
    fernet = _CACHE.get("fernet")
    if fernet is not None:
        return fernet
    try:
        from cryptography.fernet import Fernet
    except Exception as e:  # pragma: no cover - cryptography luôn có trong requirements
        raise TokenError(tr("cryptography is required: {0}").format(e))
    secret = "".join(_SECRET_PARTS).encode("utf-8")
    key = hashlib.pbkdf2_hmac("sha256", secret, SALT, ITERATIONS, dklen=32)
    fernet = Fernet(base64.urlsafe_b64encode(key))
    _CACHE["fernet"] = fernet
    return fernet


# ══════════════════════════════════════════════════════════════
#  MÃ HOÁ / GIẢI MÃ
# ══════════════════════════════════════════════════════════════
def encrypt_bytes(data):
    """Mã hoá bytes token thành blob có magic header."""
    if not data:
        raise TokenError(tr("Token data is empty."))
    return MAGIC + _fernet().encrypt(bytes(data))


def decrypt_bytes(blob):
    """Giải mã blob do :func:`encrypt_bytes` tạo ra."""
    if not blob:
        raise TokenError(tr("Token file is empty."))
    if not blob.startswith(MAGIC):
        raise TokenError(tr("Token file is not encrypted with this app's key."))
    try:
        return _fernet().decrypt(blob[len(MAGIC):])
    except Exception:
        raise TokenError(tr("Cannot decrypt token file (wrong key or corrupted data)."))


def is_encrypted(path):
    return os.path.splitext(path or "")[1].lower() == ".enc"


# ══════════════════════════════════════════════════════════════
#  TÌM FILE TOKEN
# ══════════════════════════════════════════════════════════════
def _search_dirs():
    """Các thư mục có thể chứa token, theo thứ tự ưu tiên."""
    candidates = []
    if getattr(sys, "frozen", False):
        candidates.append(os.path.dirname(sys.executable))
    bundle = getattr(sys, "_MEIPASS", "")
    if bundle:
        candidates.append(bundle)
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.dirname(here))  # thư mục project khi chạy source
    candidates.append(os.getcwd())

    out = []
    seen = set()
    for folder in candidates:
        if not folder:
            continue
        norm = os.path.normcase(os.path.abspath(folder))
        if norm in seen or not os.path.isdir(folder):
            continue
        seen.add(norm)
        out.append(os.path.abspath(folder))
    return out


def find_token_file():
    """Trả về đường dẫn token đang dùng: ``token.enc`` trước, rồi ``token.pickle``."""
    folders = _search_dirs()
    for name in (ENCRYPTED_NAME, PLAIN_NAME):
        for folder in folders:
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                return path
    return ""


def default_output(src_path):
    """Đường dẫn mặc định cho file mã hoá: cùng thư mục với file nguồn."""
    folder = os.path.dirname(os.path.abspath(src_path)) or os.getcwd()
    return os.path.join(folder, ENCRYPTED_NAME)


# ══════════════════════════════════════════════════════════════
#  ĐỌC / GHI
# ══════════════════════════════════════════════════════════════
def load_bytes(path):
    """Đọc token đã giải mã. Tự nhận file mã hoá qua magic header."""
    if not path or not os.path.isfile(path):
        raise TokenError(tr("Token file not found: {0}").format(path or "—"))
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise TokenError(tr("Cannot read token file: {0}").format(e))
    if raw.startswith(MAGIC):
        return decrypt_bytes(raw)
    if is_encrypted(path):
        # Một số công cụ/editor cắt mất magic header → vẫn thử giải mã trực tiếp
        try:
            return _fernet().decrypt(raw)
        except Exception:
            pass
        # Hoặc file chỉ bị đổi tên thành .enc: nội dung vẫn là token thường
        if sniff(raw) in ("pickle", "json"):
            return raw
        raise TokenError(tr("Token file is not encrypted with this app's key."))
    return raw


def sniff(raw):
    """Đoán nội dung token: 'encrypted' | 'pickle' | 'json' | 'zip' | ''."""
    if not raw:
        return ""
    if raw.startswith(MAGIC):
        return "encrypted"
    if raw.startswith(b"PK\x03\x04") or raw.startswith(b"PK\x05\x06"):
        return "zip"
    head = raw.lstrip(b"\xef\xbb\xbf \t\r\n")
    if head[:1] in (b"{", b"["):
        return "json"
    if head[:1] in (b"\x80", b"\x81", b"\x82") or head[:1] == b"c":
        return "pickle"
    return ""


def save_bytes(path, data):
    """Ghi token, tự mã hoá nếu đích có đuôi ``.enc`` (ghi qua file tạm)."""
    blob = encrypt_bytes(data) if is_encrypted(path) else bytes(data)
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(blob)
    os.replace(tmp, path)


def encrypt_file(src_path, dst_path=""):
    """Mã hoá ``token.pickle`` thành ``token.enc``; trả về đường dẫn đích."""
    if not src_path or not os.path.isfile(src_path):
        raise TokenError(tr("Source token not found: {0}").format(src_path or "—"))
    dst_path = dst_path or default_output(src_path)
    with open(src_path, "rb") as f:
        data = f.read()
    if data.startswith(MAGIC):
        raise TokenError(tr("Source file is already encrypted."))
    save_bytes(dst_path, data)
    return dst_path


# ══════════════════════════════════════════════════════════════
#  OAUTH 2.0 PKCE LOOPBACK LOGIN
# ══════════════════════════════════════════════════════════════
def load_oauth_client(path):
    """Đọc Google Cloud OAuth client JSON (Desktop ``installed`` hoặc ``web``)."""
    if not path or not os.path.isfile(path):
        raise TokenError(tr("OAuth client secret file not found: {0}").format(path or "—"))
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            raw = json.load(f)
    except Exception as e:
        raise TokenError(f"Cannot parse OAuth client secret JSON: {e}")

    if not isinstance(raw, dict):
        raise TokenError("OAuth client secret JSON must be a JSON object.")

    if isinstance(raw.get("installed"), dict):
        client_type = "installed"
        cfg = raw["installed"]
    elif isinstance(raw.get("web"), dict):
        client_type = "web"
        cfg = raw["web"]
    else:
        raise TokenError("OAuth client JSON must contain an 'installed' or 'web' section.")

    client_id = (cfg.get("client_id") or "").strip()
    client_secret = (cfg.get("client_secret") or "").strip()
    if not client_id or not client_secret:
        raise TokenError("OAuth client JSON is missing 'client_id' or 'client_secret'.")

    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "auth_uri": (cfg.get("auth_uri") or DEFAULT_AUTH_URI).strip(),
        "token_uri": (cfg.get("token_uri") or DEFAULT_TOKEN_URI).strip(),
        "redirect_uris": list(cfg.get("redirect_uris") or []),
        "client_type": client_type,
    }


def build_pkce_pair():
    """Tạo cặp ``(code_verifier, code_challenge)`` chuẩn S256."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_auth_url(client, redirect_uri, state, code_challenge, scopes=DEFAULT_DRIVE_SCOPES):
    """Tạo URL uỷ quyền Google OAuth 2.0 có PKCE + offline refresh token."""
    params = {
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    parsed = urllib.parse.urlsplit(client["auth_uri"])
    existing = urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
    query = urllib.parse.urlencode(existing + list(params.items()))
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, query, parsed.fragment))


def exchange_code_for_token(
    client,
    code,
    redirect_uri,
    code_verifier,
    scopes=DEFAULT_DRIVE_SCOPES,
    http_post=None,
):
    """Đổi authorization code lấy access token + refresh token chuẩn hoá."""
    if not code:
        raise TokenError("Authorization code is empty.")

    form = {
        "code": code,
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": code_verifier,
    }
    if http_post is None:
        import requests

        def _post(url, data=None, timeout=30):
            return requests.post(url, data=data, timeout=timeout)

        post_fn = _post
    else:
        post_fn = http_post

    try:
        resp = post_fn(client["token_uri"], data=form, timeout=30)
    except Exception as e:
        raise TokenError(f"OAuth token exchange request failed: {e}")

    try:
        payload = resp.json()
    except Exception:
        payload = None

    if resp.status_code != 200 or not isinstance(payload, dict) or payload.get("error"):
        err_msg = ""
        if isinstance(payload, dict):
            err = payload.get("error") or ""
            desc = payload.get("error_description") or ""
            err_msg = f"{err}: {desc}".strip(": ")
        if not err_msg:
            err_msg = (getattr(resp, "text", "") or "").strip() or f"HTTP {resp.status_code}"
        raise TokenError(f"Google token exchange failed: {err_msg}")

    access_token = (payload.get("access_token") or payload.get("token") or "").strip()
    refresh_token = (payload.get("refresh_token") or "").strip()
    if not access_token:
        raise TokenError("Google token response is missing access_token.")
    if not refresh_token:
        raise TokenError(
            "Google did not return a refresh_token. Revoke previous app access at "
            "https://myaccount.google.com/permissions and run login again."
        )

    raw_scope = payload.get("scope")
    if isinstance(raw_scope, str) and raw_scope.strip():
        granted_scopes = [s for s in raw_scope.split() if s]
    elif isinstance(raw_scope, list) and raw_scope:
        granted_scopes = [str(s) for s in raw_scope if s]
    else:
        granted_scopes = list(scopes)

    try:
        expires_in = int(payload.get("expires_in") or 3600)
    except (TypeError, ValueError):
        expires_in = 3600

    return {
        "token": access_token,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_uri": client["token_uri"],
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "scopes": granted_scopes,
        "token_type": payload.get("token_type") or "Bearer",
        "expires_at": int(time.time()) + expires_in,
    }


def _resolve_loopback_target(client):
    """Chọn địa chỉ bind HTTP cục bộ + redirect_uri tương ứng."""
    if client.get("client_type") == "installed":
        return "127.0.0.1", 0, None

    for uri in client.get("redirect_uris") or ():
        parsed = urllib.parse.urlsplit(str(uri))
        host = (parsed.hostname or "").lower()
        if parsed.scheme == "http" and host in ("127.0.0.1", "localhost"):
            bind_host = "127.0.0.1"
            bind_port = parsed.port or 0
            return bind_host, bind_port, parsed

    raise TokenError(
        "Web OAuth client requires an http://127.0.0.1 or http://localhost redirect_uri; "
        "Desktop App ('installed') OAuth client JSON is recommended."
    )


def login_and_save(
    client_secret_path,
    dst_path="",
    scopes=DEFAULT_DRIVE_SCOPES,
    timeout=300.0,
    open_browser=True,
    http_post=None,
    on_auth_url=None,
):
    """Mở luồng đăng nhập OAuth 2.0 loopback và lưu ``token.enc`` mã hoá."""
    client = load_oauth_client(client_secret_path)
    bind_host, bind_port, explicit_redirect = _resolve_loopback_target(client)
    state = secrets.token_urlsafe(32)
    verifier, challenge = build_pkce_pair()

    result = {"done": False, "code": "", "error": ""}
    expected_path = explicit_redirect.path if explicit_redirect else "/"
    if not expected_path:
        expected_path = "/"

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002 - BaseHTTPRequestHandler signature
            return

        def _send_html(self, status, title, body):
            page = (
                "<!doctype html><html><head><meta charset='utf-8'>"
                f"<title>{html.escape(title)}</title>"
                "<style>body{font-family:system-ui,sans-serif;background:#0b0d10;color:#eef2f7;"
                "display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;}"
                ".card{background:#151a22;border:1px solid #2b3444;border-radius:12px;"
                "padding:28px 32px;max-width:460px;line-height:1.5;}"
                "h2{margin:0 0 10px;font-size:18px;}</style></head>"
                f"<body><div class='card'><h2>{html.escape(title)}</h2>"
                f"<p>{html.escape(body)}</p></div></body></html>"
            ).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler method name
            parsed = urllib.parse.urlsplit(self.path)
            if parsed.path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if explicit_redirect and parsed.path not in (expected_path, "/"):
                self.send_response(404)
                self.end_headers()
                return

            params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
            if "error" in params:
                err = params["error"][0]
                desc = params.get("error_description", [""])[0]
                msg = f"{err}: {desc}".strip(": ")
                result["error"] = f"Google OAuth authorization declined: {msg}"
                result["done"] = True
                self._send_html(400, "Authorization Failed", result["error"])
                return

            got_state = (params.get("state") or [""])[0]
            if got_state != state:
                result["error"] = "OAuth state mismatch."
                result["done"] = True
                self._send_html(400, "Invalid OAuth State", result["error"])
                return

            code = (params.get("code") or [""])[0].strip()
            if not code:
                result["error"] = "Missing authorization code in callback."
                result["done"] = True
                self._send_html(400, "Missing Code", result["error"])
                return

            result["code"] = code
            result["done"] = True
            self._send_html(
                200,
                "UR Tools — Authorization Complete",
                "Google Drive login succeeded. You can close this browser tab and return to UR Tools.",
            )

    class LoopbackServer(http.server.HTTPServer):
        allow_reuse_address = True

    server = LoopbackServer((bind_host, bind_port), CallbackHandler)
    try:
        server.timeout = 0.5
        if explicit_redirect:
            host = explicit_redirect.hostname or "127.0.0.1"
            port = explicit_redirect.port or server.server_port
            path = explicit_redirect.path or ""
            redirect_uri = urllib.parse.urlunsplit((explicit_redirect.scheme, f"{host}:{port}", path, "", ""))
        else:
            redirect_uri = f"http://127.0.0.1:{server.server_port}"

        auth_url = build_auth_url(client, redirect_uri, state, challenge, scopes=scopes)
        if on_auth_url is not None:
            on_auth_url(auth_url)
        else:
            print(f"AUTH_URL: {auth_url}", flush=True)
            print("Waiting for Google sign-in in browser...", flush=True)
            if open_browser:
                webbrowser.open(auth_url)

        deadline = time.monotonic() + float(timeout)
        while not result["done"]:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            server.timeout = min(0.5, remaining)
            server.handle_request()
    finally:
        server.server_close()

    if not result["done"]:
        raise TokenError("Timed out waiting for Google sign-in callback.")
    if result["error"]:
        raise TokenError(result["error"])

    token_dict = exchange_code_for_token(
        client,
        result["code"],
        redirect_uri,
        verifier,
        scopes=scopes,
        http_post=http_post,
    )

    dst = dst_path or os.path.join(
        os.path.dirname(os.path.abspath(client_secret_path)), ENCRYPTED_NAME
    )
    save_bytes(dst, json.dumps(token_dict, indent=2).encode("utf-8"))
    return dst, token_dict


def verify_drive_token(token_path):
    """Kiểm tra token đã lưu bằng Google Drive API ``about().get``."""
    from core.gdrive import _load_credentials
    from googleapiclient.discovery import build

    creds = _load_credentials(token_path)
    service = build("drive", "v3", credentials=creds, cache_discovery=False)
    info = service.about().get(fields="user(emailAddress,displayName)").execute() or {}
    user = info.get("user") or {}
    return {
        "email": user.get("emailAddress") or "",
        "name": user.get("displayName") or "",
    }


# ══════════════════════════════════════════════════════════════
#  CLI: python -m core.tokenstore [info|doctor|encrypt|decrypt|login]
# ══════════════════════════════════════════════════════════════
def _describe(data, path):
    """In chẩn đoán token đã giải mã: pickle / json / credentials hợp lệ."""
    import pickle

    print("Using:", path)
    print("Encrypted file:", os.path.splitext(path)[1].lower() == ".enc"
          or _is_magic_file(path))
    print("Plaintext size:", len(data), "bytes")
    kind = sniff(data)
    print("Content:", kind or "unknown", "| first bytes:", data[:8].hex(" "))

    obj = None
    for blob in (data, data.lstrip(b"\xef\xbb\xbf \t\r\n")):
        try:
            obj = pickle.loads(blob)
            break
        except Exception:
            continue
    if isinstance(obj, dict):
        keys = sorted(str(k) for k in obj)
        print("Pickle dict keys:", ", ".join(keys))
        print("Has refresh_token:", bool(obj.get("refresh_token")))
        print("Has access token:", bool(obj.get("token") or obj.get("access_token")))
        print("RESULT: OK (dict token)")
        return 0
    if obj is not None:
        print("Pickle object:", type(obj).__name__)
        print("Has refresh_token:", bool(getattr(obj, "refresh_token", None)))
        print("Scopes:", getattr(obj, "scopes", None))
        print("RESULT: OK (credentials object)")
        return 0

    import json
    try:
        parsed = json.loads(data.decode("utf-8-sig"))
    except Exception:
        parsed = None
    if isinstance(parsed, dict):
        print("JSON keys:", ", ".join(sorted(str(k) for k in parsed)))
        if "installed" in parsed or "web" in parsed:
            print("RESULT: FAIL — this is a client secret file, not a token")
            return 1
        print("Has refresh_token:", bool(parsed.get("refresh_token")))
        print("Has access token:", bool(parsed.get("token") or parsed.get("access_token")))
        print("Scopes:", parsed.get("scopes") or parsed.get("scope"))
        print("RESULT: OK (json token)")
        return 0

    print("RESULT: FAIL — not a pickle, not JSON, not an encrypted blob")
    print("Re-create token.pickle by signing in again, then run:")
    print("  python -m core.tokenstore encrypt token.pickle")
    return 1


def _is_magic_file(path):
    try:
        with open(path, "rb") as f:
            return f.read(len(MAGIC)) == MAGIC
    except OSError:
        return False


def _main(argv):
    action = (argv[0] if argv else "info").lower()

    if action in ("info", "doctor", "-i", "check"):
        path = argv[1] if len(argv) > 1 else find_token_file()
        if not path:
            print("No token found. Put token.enc next to the app, or run:")
            print("  python -m core.tokenstore encrypt token.pickle")
            return 1
        try:
            data = load_bytes(path)
        except TokenError as e:
            print("Using:", path)
            try:
                with open(path, "rb") as f:
                    head = f.read(8)
                print("File size:", os.path.getsize(path), "bytes")
                print("Content:", sniff(head) or "unknown", "| first bytes:", head.hex(" "))
            except OSError:
                pass
            print("RESULT: FAIL —", e)
            return 1
        return _describe(data, path)

    if action in ("encrypt", "-e", "enc"):
        src = argv[1] if len(argv) > 1 else PLAIN_NAME
        dst = argv[2] if len(argv) > 2 else ""
        try:
            out = encrypt_file(src, dst)
            raw = load_bytes(out)
        except TokenError as e:
            print("ERROR:", e)
            return 1
        print("Encrypted {0} -> {1} ({2} bytes plaintext)".format(src, out, len(raw)))
        kind = sniff(raw)
        if kind != "pickle" and kind != "json":
            print("WARNING: nội dung không giống pickle/JSON — kiểm tra lại file nguồn.")
            return 1
        return 0

    if action in ("decrypt", "-d", "dec"):
        src = argv[1] if len(argv) > 1 else ENCRYPTED_NAME
        dst = argv[2] if len(argv) > 2 else ""
        try:
            data = load_bytes(src)
        except TokenError as e:
            print("ERROR:", e)
            return 1
        if not dst:
            return _describe(data, src)
        with open(dst, "wb") as f:
            f.write(data)
        print("Wrote", dst)
        return 0

    if action in ("login", "-l", "auth"):
        src = argv[1] if len(argv) > 1 else DEFAULT_CLIENT_SECRET_NAME
        dst = argv[2] if len(argv) > 2 else ENCRYPTED_NAME
        try:
            out, _token = login_and_save(src, dst)
        except TokenError as e:
            print("ERROR:", e)
            return 1
        print(f"Saved encrypted token -> {out}")
        try:
            who = verify_drive_token(out)
            label = who.get("email") or who.get("name") or "authorized user"
            print(f"DRIVE_CHECK: OK ({label})")
        except Exception as e:
            print(f"DRIVE_CHECK: WARN — {e}")
        return 0

    print("Usage: python -m core.tokenstore [info|doctor|encrypt|decrypt|login] [nguồn] [đích]")
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
