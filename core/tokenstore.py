"""Mã hoá ``token.pickle`` của Google Drive thành ``token.enc`` nhúng kèm app.

``token.pickle`` chứa refresh token nên không phát hành nguyên bản. Module này
mã hoá bằng Fernet với khoá dẫn xuất từ secret nhúng trong app, giải mã trong
bộ nhớ khi cần — không ghi plaintext ra đĩa.

Tạo file mã hoá (chạy một lần trên máy build):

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
import os
import sys

from core.translator import tr

MAGIC = b"NTFTOKEN1\n"
SALT = b"NTFlashTool::gdrive::token::v1"
ITERATIONS = 180_000
ENCRYPTED_NAME = "token.enc"
PLAIN_NAME = "token.pickle"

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
#  CLI: python -m core.tokenstore [info|doctor|encrypt|decrypt] [nguồn] [đích]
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

    print("Usage: python -m core.tokenstore [info|doctor|encrypt|decrypt] [nguồn] [đích]")
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
