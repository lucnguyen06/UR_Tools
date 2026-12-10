"""Truy vấn ROM trên Google Drive, tìm theo codename và tải về.

Ba chế độ truy cập, tự chọn theo thứ tự ưu tiên:

* ``token.pickle``  → Drive API v3 có xác thực: tìm theo codename, tải file lớn,
  truy cập được My Drive và Shared Drive của chính user.
* API key           → Drive API v3 công khai (thư mục chia sẻ "Anyone with link").
* Không có gì       → đọc trang ``embeddedfolderview`` của thư mục công khai và
  tải qua ``drive.usercontent.google.com``.
"""
import html
import json
import os
import pickle
import re
import shutil
import socket
import threading
import time
import uuid

import requests
from core.events import WorkerThread, signal

from core.archive import (CHUNK_SIZE, DownloadCancelled, archive_kind,
                          archive_stem, extract_archive, find_install_config,
                          safe_filename, unique_dir)
from core.translator import tr

DRIVE_API = "https://www.googleapis.com/drive/v3/files"
DRIVE_DOWNLOAD = "https://drive.usercontent.google.com/download"
DRIVE_FOLDER_VIEW = "https://drive.google.com/embeddedfolderview"
API_FOLDER_MIME = "application/vnd.google-apps.folder"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) URTools"
REQUEST_TIMEOUT = (15, 90)
# Timeout khi tải: read ngắn để một kết nối chết không giữ thread quá lâu.
# Độ nhạy của nút Huỷ đến từ việc kiểm tra cờ sau mỗi RANGE_CHUNK (512 KB),
# không phải từ timeout này.
DOWNLOAD_TIMEOUT = (10, 4)

# Tải song song nhiều kết nối: mỗi kết nối một khoảng byte riêng nên tốc độ
# cộng dồn, vượt giới hạn Google áp cho từng kết nối.
PARALLEL_CONNECTIONS = 8
PARALLEL_MIN_SIZE = 8 * 1024 * 1024
STREAM_CHUNK = 1024 * 1024
RANGE_CHUNK = 512 * 1024

FILE_FIELDS = "id,name,size,mimeType,modifiedTime,parents"

_FOLDER_ID_RE = re.compile(r"/folders/([A-Za-z0-9_-]+)")
_QUERY_ID_RE = re.compile(r"[?&]id=([A-Za-z0-9_-]+)")
_PLAIN_ID_RE = re.compile(r"^[A-Za-z0-9_-]{10,}$")
_DRIVE_FILE_ID_RE = re.compile(r"/(?:file/d|document/d|spreadsheets/d)/([A-Za-z0-9_-]+)")
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_ENTRY_RE = re.compile(r'<div class="flip-entry"', re.IGNORECASE)
_ANCHOR_RE = re.compile(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.IGNORECASE | re.DOTALL)
_FORM_VALUE_TMPL = r'name="?{0}"?[^>]*value="([^"]+)"'
_TOKEN_SPLIT_RE = re.compile(r"[^a-z0-9]+")
_CONTENT_RANGE_RE = re.compile(r"/(\d+)\s*$")

# Khớp codename ngắn hơn ngưỡng này thì bỏ, tránh khớp nhầm từ chung
MIN_CODENAME_LEN = 4
_IGNORED_ROM_SUBFOLDERS = frozenset({"source"})
_OS_FOLDER_RE = re.compile(r"^(?:hyper\s*)?os[\s._-]*(\d+(?:\.\d+)?)$", re.IGNORECASE)
_NAMED_OS_FOLDER_RE = re.compile(
    r"^(coloros|miui|oxygenos|realmeui)[\s._-]*(\d+(?:\.\d+)?)$", re.IGNORECASE
)
_NAMED_OS_CANONICAL = {
    "coloros": "ColorOS",
    "miui": "MIUI",
    "oxygenos": "OxygenOS",
    "realmeui": "RealmeUI",
}
_NUMERIC_VER_RE = re.compile(r"^\d+(?:\.\d+)?$")
_OS_FILE_RE = re.compile(
    r"(?:^|[^a-z0-9])(?:hyperos[\s._-]*|os)(\d+)(?:\.(\d+))?(?:\.(\d+))?",
    re.IGNORECASE,
)
_NAMED_OS_FILE_RE = re.compile(
    r"(?:^|[^a-z0-9])(coloros|miui|oxygenos|realmeui)[\s._-]*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_VERSION_NUM_RE = re.compile(r"(\d+(?:\.\d+)?)")


class GDriveError(Exception):
    """Lỗi khi truy vấn/tải ROM từ Google Drive."""


class AuthError(GDriveError):
    """token.pickle không dùng được (hỏng, hết hạn, thiếu quyền)."""


class _RangeUnsupported(GDriveError):
    """Máy chủ bỏ qua Range request và trả cả file → phải tải một luồng."""


# ══════════════════════════════════════════════════════════════
#  TIỆN ÍCH
# ══════════════════════════════════════════════════════════════
def parse_folder_id(value):
    """Chấp nhận link chia sẻ đầy đủ, link có ``?id=`` hoặc ID trần."""
    value = (value or "").strip()
    if not value:
        return ""
    m = _FOLDER_ID_RE.search(value)
    if m:
        return m.group(1)
    m = _QUERY_ID_RE.search(value)
    if m:
        return m.group(1)
    return value if _PLAIN_ID_RE.match(value) else ""


def human_size(size):
    """Đổi số byte sang chuỗi dễ đọc."""
    if not size:
        return ""
    size = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return "{0:.1f} {1}".format(size, unit) if unit != "B" else "{0} B".format(int(size))
        size /= 1024


def human_speed(bytes_per_second):
    """Đổi tốc độ byte/giây sang chuỗi dễ đọc, ví dụ '24.3 MB/s'."""
    if not bytes_per_second or bytes_per_second <= 0:
        return ""
    return "{0}/s".format(human_size(bytes_per_second))


class _ProgressReporter:
    """Gộp progress + status, giới hạn tần suất phát signal (nhiều thread gọi).

    ``progress`` nhận phần trăm (0-100), ``status`` nhận (đã tải, tổng).
    """

    def __init__(self, progress, status, total, interval=0.25):
        self.progress = progress
        self.status = status
        self.total = int(total or 0)
        self.interval = interval
        self.done = 0
        self._last = 0.0
        self._lock = threading.Lock()

    def add(self, count):
        with self._lock:
            self.done += count
            done = self.done
        self._emit(done)

    def _emit(self, done):
        with self._lock:
            now = time.monotonic()
            if now - self._last < self.interval:
                return
            self._last = now
        if self.total and self.progress:
            self.progress(min(int(done * 100 / self.total), 100))
        if self.status:
            self.status(done, self.total)


class _SpeedMeter:
    """Đo tốc độ tải thời gian thực (làm mượt để số không nhảy loạn)."""

    def __init__(self, smoothing=0.3):
        self.smoothing = smoothing
        self._start = time.monotonic()
        self._last_time = self._start
        self._last_bytes = 0
        self._speed = 0.0

    def speed(self, downloaded):
        """Trả về tốc độ byte/giây hiện tại."""
        now = time.monotonic()
        elapsed = now - self._last_time
        if elapsed < 0.2:
            return self._speed
        delta = max(int(downloaded) - self._last_bytes, 0)
        current = delta / elapsed
        self._speed = (self.smoothing * current
                       + (1.0 - self.smoothing) * self._speed)
        self._last_time = now
        self._last_bytes = int(downloaded)
        return self._speed

    def eta(self, downloaded, total):
        """Chuỗi thời gian còn lại, ví dụ '2 min 10 s'."""
        if not total or not self._speed or self._speed <= 0:
            return ""
        remaining = max(int(total) - int(downloaded), 0)
        if remaining <= 0:
            return ""
        seconds = int(remaining / self._speed)
        return human_duration(seconds)


def human_duration(seconds):
    """Đổi số giây sang chuỗi ngắn: '45 s', '3 min 20 s', '1 h 05 min'."""
    seconds = int(seconds or 0)
    if seconds < 60:
        return "{0} s".format(seconds)
    minutes, secs = divmod(seconds, 60)
    if minutes < 60:
        return "{0} min {1:02d} s".format(minutes, secs)
    hours, minutes = divmod(minutes, 60)
    return "{0} h {1:02d} min".format(hours, minutes)



def _norm_codename(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def extract_os_version(folder_parts, filename=""):
    """Suy ra phiên bản OS từ đường dẫn thư mục trước, sau đó mới tới tên file."""
    parts = [str(p).strip() for p in (folder_parts or ()) if str(p).strip()]
    for i in range(len(parts) - 1, -1, -1):
        seg = parts[i]
        m = _OS_FOLDER_RE.match(seg)
        if m:
            return f"OS{m.group(1)}"
        m = _NAMED_OS_FOLDER_RE.match(seg)
        if m:
            brand = _NAMED_OS_CANONICAL.get(m.group(1).lower(), m.group(1))
            return f"{brand} {m.group(2)}"
        if i + 1 < len(parts):
            if seg.lower() in ("hyperos", "hyperur", "os") and _NUMERIC_VER_RE.match(parts[i + 1]):
                return f"OS{parts[i + 1]}"

    fname = filename or ""
    m = _OS_FILE_RE.search(fname)
    if m:
        major, minor, patch = m.group(1), m.group(2), m.group(3)
        if minor and minor != "0" and not patch:
            return f"OS{major}.{minor}"
        return f"OS{major}"
    m = _NAMED_OS_FILE_RE.search(fname)
    if m:
        brand = _NAMED_OS_CANONICAL.get(m.group(1).lower(), m.group(1))
        return f"{brand} {m.group(2)}"
    return ""


def _os_sort_key(os_version):
    """Sắp xếp OS version lớn hơn lên trước (OS4 < OS3 < OS2 < '')."""
    m = _VERSION_NUM_RE.search(os_version or "")
    if not m:
        return (1, 0.0)
    try:
        return (0, -float(m.group(1)))
    except ValueError:
        return (1, 0.0)


def split_query_and_os_filters(query):
    """Tách danh sách codename và bộ lọc OS version (vd ``'fuxi os2'``)."""
    tokens = [t.strip() for t in (query or "").replace(",", " ").split() if t.strip()]
    if not tokens:
        return [], []
    codenames = []
    os_filters = []
    seen_os = set()
    for tok in tokens:
        if _OS_FOLDER_RE.match(tok) or _NAMED_OS_FOLDER_RE.match(tok):
            norm_os = extract_os_version([tok])
            key = norm_os.lower()
            if norm_os and key not in seen_os:
                seen_os.add(key)
                os_filters.append(norm_os)
        else:
            codenames.append(tok)
    if not codenames:
        return tokens, []
    return codenames, os_filters


def name_matches_codename(name, codenames, min_len=MIN_CODENAME_LEN):
    """Tên file có chứa codename không (khớp cả kiểu tiền tố).

    'myron' khớp 'myroneea_global.zip' nhưng không khớp 'myr.zip'.
    """
    tokens = [t for t in _TOKEN_SPLIT_RE.split((name or "").lower()) if t]
    for raw in codenames or []:
        codename = _norm_codename(raw)
        if not codename:
            continue
        for token in tokens:
            if token == codename:
                return True
            shorter, longer = sorted((token, codename), key=len)
            if len(shorter) >= min_len and longer.startswith(shorter):
                return True
    return False


def resolve_token_path(value=""):
    """Đường dẫn token sẽ dùng.

    Ưu tiên tham số truyền vào; nếu trống thì lấy ``token.enc`` /
    ``token.pickle`` nhúng kèm app (xem :mod:`core.tokenstore`).
    """
    value = (value or "").strip().strip('"')
    if value:
        if os.path.isfile(value):
            return os.path.abspath(value)
        from core.archive import app_dir
        candidate = os.path.join(app_dir(), os.path.basename(value))
        if os.path.isfile(candidate):
            return candidate

    from core.tokenstore import find_token_file
    return find_token_file()


TOKEN_URI = "https://oauth2.googleapis.com/token"


def _credentials_from_mapping(data, source):
    """Dựng ``Credentials`` từ dict (pickle kiểu cũ hoặc file token.json)."""
    from google.oauth2.credentials import Credentials

    token = data.get("token") or data.get("access_token")
    refresh = data.get("refresh_token")
    if not token and not refresh:
        raise AuthError(tr("Token file has no token or refresh_token: {0}").format(source))

    scopes = data.get("scopes") or data.get("scope") or None
    if isinstance(scopes, str):
        scopes = [s for s in scopes.replace(",", " ").split() if s]

    kwargs = dict(
        token=token,
        refresh_token=refresh,
        token_uri=data.get("token_uri") or TOKEN_URI,
        client_id=data.get("client_id"),
        client_secret=data.get("client_secret"),
        scopes=scopes,
    )
    # google-auth từ chối tham số None ở vài phiên bản → bỏ khoá rỗng
    kwargs = {k: v for k, v in kwargs.items() if v is not None}
    return Credentials(**kwargs)


def _parse_token_blob(raw, source):
    """Biến bytes token thành object credentials.

    Chấp nhận: pickle ``Credentials``, pickle ``dict``, pickle kiểu oauth2client,
    và file JSON (token.json). Có bỏ BOM/khoảng trắng đầu file vì hay gặp khi
    file bị lưu lại bằng editor trên Windows.
    """
    candidates = [raw]
    stripped = raw.lstrip(b"\xef\xbb\xbf \t\r\n")
    if stripped != raw:
        candidates.append(stripped)

    head = raw[:16]
    last_error = None
    for blob in candidates:
        try:
            obj = pickle.loads(blob)
        except Exception as e:
            last_error = e
            continue
        if obj is None:
            raise AuthError(tr("Token file is empty."))
        if isinstance(obj, dict):
            return _credentials_from_mapping(obj, source)
        return obj

    # Không phải pickle → thử JSON (token.json / token mở rộng)
    for blob in candidates:
        try:
            data = json.loads(blob.decode("utf-8-sig"))
        except Exception:
            continue
        if isinstance(data, dict):
            if isinstance(data.get("installed") or data.get("web"), dict):
                raise AuthError(tr(
                    "This is an OAuth client secret file, not a token. Create token.pickle by signing in first."))
            return _credentials_from_mapping(data, source)

    hint = tr("Token file is not a valid Google Drive credential")
    if raw.startswith(b"PK\x03\x04"):
        hint = tr("Token file is a .zip/.docx archive, not a token")
    elif raw[:1] in (b"{", b"["):
        hint = tr("Token file looks like JSON but cannot be read")
    elif b"\xef\xbb\xbf" == raw[:3]:
        hint = tr("Token file has a UTF-8 BOM and cannot be read")
    raise AuthError("{0}: {1} (first bytes: {2}; error: {3})".format(
        hint, source, head.hex(" "), last_error or "unknown"))


def _load_credentials(token_path):
    """Đọc token (giải mã nếu là ``token.enc``) và refresh nếu cần.

    Hỗ trợ cả ``google.oauth2.credentials.Credentials`` (pickle chuẩn của
    google-auth) và object kiểu oauth2client cũ.
    """
    from core import tokenstore

    if not token_path or not os.path.isfile(token_path):
        raise AuthError(tr(
            "Google Drive login not found (token.enc). Put token.enc next to the app."))
    try:
        raw = tokenstore.load_bytes(token_path)
    except tokenstore.TokenError as e:
        raise AuthError(str(e))
    except Exception as e:
        raise AuthError(tr("Cannot read token file: {0}").format(e))

    creds = _parse_token_blob(raw, token_path)

    # Object kiểu oauth2client: chuyển sang Credentials của google-auth
    if not hasattr(creds, "valid"):
        mapping = {
            "token": getattr(creds, "access_token", None),
            "refresh_token": getattr(creds, "refresh_token", None),
            "token_uri": getattr(creds, "token_uri", None) or TOKEN_URI,
            "client_id": getattr(creds, "client_id", None),
            "client_secret": getattr(creds, "client_secret", None),
            "scopes": getattr(creds, "scopes", None),
        }
        try:
            creds = _credentials_from_mapping(mapping, token_path)
        except AuthError:
            raise
        except Exception as e:
            raise AuthError(tr("Unsupported token file format: {0}").format(e))

    if not getattr(creds, "valid", False):
        if not getattr(creds, "refresh_token", None):
            raise AuthError(
                tr("The Google Drive token has no refresh token. Create token.enc again with Drive scope."))
        try:
            from google.auth.transport.requests import Request
            creds.refresh(Request())
        except Exception as e:
            raise AuthError(tr("Cannot refresh the Google Drive token: {0}").format(e))
        # Lưu lại access token mới để lần sau khỏi refresh (tự mã hoá nếu là .enc)
        try:
            from core import tokenstore
            tokenstore.save_bytes(token_path, pickle.dumps(creds))
        except Exception:
            pass
    return creds


# ══════════════════════════════════════════════════════════════
#  CLIENT
# ══════════════════════════════════════════════════════════════
class GDriveClient:
    """Client Drive: ưu tiên token nhúng (``token.enc``), sau đó API key, cuối cùng là public."""

    def __init__(self, api_key="", token_path=""):
        self.api_key = (api_key or "").strip()
        # token_path rỗng → tự tìm token.enc/token.pickle đi kèm app
        self.token_path = resolve_token_path(token_path)
        self._service = None
        self._creds = None
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": USER_AGENT})

    # ── Khởi tạo service ──────────────────────────────────────
    def _service_credentials(self):
        """Credentials đã đọc/refresh (cache trong client)."""
        if self._creds is None:
            self._creds = _load_credentials(self.token_path)
        return self._creds

    def _get_service(self):
        if self._service is not None:
            return self._service
        creds = self._service_credentials()
        try:
            from googleapiclient.discovery import build
            self._service = build("drive", "v3", credentials=creds,
                                  cache_discovery=False)
        except Exception as e:
            raise AuthError(tr("Cannot start Google Drive client: {0}").format(e))
        return self._service

    def _has_token(self):
        return bool(self.token_path)

    # ── Liệt kê ──────────────────────────────────────────────
    def list_entries(self, folder_id):
        if self._has_token():
            return self._list_service(folder_id)
        if self.api_key:
            try:
                return self._list_api(folder_id)
            except GDriveError as api_error:
                # API key sai/hết hạn mà thư mục vẫn công khai → vẫn dùng được
                try:
                    return self._list_public(folder_id)
                except GDriveError:
                    raise api_error
        return self._list_public(folder_id)

    def _service_list(self, query, page_token=None, cancel=None):
        """Một trang kết quả Drive API."""
        service = self._get_service()
        params = {
            "q": query,
            "fields": "nextPageToken, files({0})".format(FILE_FIELDS),
            "pageSize": 1000,
            "supportsAllDrives": True,
            "includeItemsFromAllDrives": True,
            "pageToken": page_token,
        }
        try:
            data = service.files().list(**params).execute()
        except Exception as e:
            raise GDriveError(self._friendly_error(e))
        return data

    @staticmethod
    def _friendly_error(error):
        text = str(error)
        if "invalid_grant" in text or "Token has been expired" in text:
            return tr("The Google Drive token expired. Create token.enc again.")
        if "insufficientPermissions" in text or "insufficient permission" in text.lower():
            return tr("The Google Drive token lacks Drive permission. Create token.enc again with Drive scope.")
        if "404" in text or "notFound" in text:
            return tr("Google Drive folder not found. Check the folder ID and access rights.")
        return tr("Google Drive error: {0}").format(text[:400])

    def _list_service(self, folder_id):
        entries = []
        page_token = None
        while True:
            data = self._service_list(
                "'{0}' in parents and trashed = false".format(folder_id), page_token)
            entries.extend(self._entry_from_service(f) for f in data.get("files", []))
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return entries

    @staticmethod
    def _entry_from_service(f):
        size = f.get("size")
        return {
            "id": f.get("id", ""),
            "name": f.get("name", ""),
            "size": int(size) if str(size).isdigit() else None,
            "is_folder": f.get("mimeType") == API_FOLDER_MIME,
            "modified": f.get("modifiedTime", ""),
        }

    def _list_api(self, folder_id):
        entries = []
        page_token = None
        while True:
            params = {
                "q": "'{0}' in parents and trashed = false".format(folder_id),
                "fields": "nextPageToken, files(id,name,size,mimeType,modifiedTime)",
                "pageSize": 1000,
                "key": self.api_key,
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            try:
                r = self._session.get(DRIVE_API, params=params, timeout=REQUEST_TIMEOUT)
            except requests.RequestException as e:
                raise GDriveError(tr("Google Drive connection error: {0}").format(e))
            if r.status_code != 200:
                raise GDriveError(self._api_error(r))
            try:
                data = r.json()
            except ValueError:
                raise GDriveError(tr("Google Drive returned invalid data."))
            entries.extend(self._entry_from_service(f) for f in data.get("files", []))
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return entries

    @staticmethod
    def _api_error(response):
        detail = ""
        try:
            err = response.json().get("error", {})
            detail = err.get("message", "") or ""
        except ValueError:
            detail = (response.text or "").strip()[:200]
        if response.status_code in (401, 403):
            return tr("Google Drive refused access ({0}). Check the API key and folder sharing.").format(
                detail or response.status_code)
        return tr("Google Drive error {0}: {1}").format(response.status_code, detail)

    def _list_public(self, folder_id):
        url = "{0}?id={1}".format(DRIVE_FOLDER_VIEW, folder_id)
        try:
            r = self._session.get(url, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as e:
            raise GDriveError(tr("Google Drive connection error: {0}").format(e))
        if r.status_code != 200:
            raise GDriveError(tr("Cannot open the Google Drive folder. Make sure it is shared publicly."))
        entries = []
        for block in _ENTRY_RE.split(r.text)[1:]:
            # Trong mỗi entry có thể có nhiều thẻ <a>; ưu tiên thẻ tiêu đề
            # (class flip-entry-title) và link trỏ tới file/thư mục Drive.
            best = None
            for m in _ANCHOR_RE.finditer(block):
                tag, href, raw_name = m.group(0), m.group(1), m.group(2)
                name = html.unescape(_HTML_TAG_RE.sub("", raw_name)).strip()
                if not name:
                    continue
                score = 0
                if "flip-entry-title" in tag:
                    score += 2
                if "/file/d/" in href or "/drive/folders/" in href:
                    score += 1
                if best is None or score > best[0]:
                    best = (score, href, name)
            if best is None:
                continue
            _, href, name = best
            is_folder = "/drive/folders/" in href or "folders/" in href
            file_m = None if is_folder else _DRIVE_FILE_ID_RE.search(href)
            file_id = ""
            if is_folder:
                folder_m = _FOLDER_ID_RE.search(href)
                file_id = folder_m.group(1) if folder_m else ""
            elif file_m:
                file_id = file_m.group(1)
            if not file_id:
                continue
            entries.append({
                "id": file_id,
                "name": name,
                "size": None,
                "is_folder": is_folder,
                "modified": "",
            })
        return entries

    # ── Quét đệ quy ───────────────────────────────────────────
    def scan(self, folder_id, recursive=True, max_depth=4, max_items=500, cancel=None):
        """Trả về danh sách file nén, kèm ``path`` tương đối trong thư mục gốc."""
        results = []
        queue = [(folder_id, "", 0)]
        visited = set()
        max_folders = 200
        while queue and len(results) < max_items and len(visited) < max_folders:
            if cancel and cancel():
                break
            current_id, prefix, depth = queue.pop(0)
            if current_id in visited:
                continue
            visited.add(current_id)
            try:
                entries = self.list_entries(current_id)
            except GDriveError:
                if depth == 0:
                    raise
                # Thư mục con không truy cập được: bỏ qua, vẫn trả kết quả khác
                continue
            for entry in entries:
                if cancel and cancel():
                    break
                rel = "{0}/{1}".format(prefix, entry["name"]) if prefix else entry["name"]
                if entry["is_folder"]:
                    if recursive and depth < max_depth:
                        queue.append((entry["id"], rel, depth + 1))
                elif archive_kind(entry["name"]):
                    item = dict(entry)
                    item["path"] = rel
                    results.append(item)
                    if len(results) >= max_items:
                        break
        results.sort(key=lambda e: (e.get("path") or "").lower())
        return results

    # ── Tìm ROM theo codename ────────────────────────────────
    def search_roms(self, codenames, folder_id="", recursive=True,
                    max_items=200, cancel=None, os_filters=None):
        """Tìm file ROM khớp codename.

        Có token: tìm trong toàn bộ Drive, hoặc chỉ trong cây thư mục
        ``folder_id`` (tìm thư mục mang tên codename rồi quét đệ quy các thư mục
        phiên bản OS bên trong, bỏ qua thư mục ``Source``).
        Không có token: quét thư mục public rồi lọc tên.
        """
        codenames = [c for c in (codenames or []) if _norm_codename(c)]
        if not codenames:
            return []

        if self._has_token():
            if folder_id:
                results = self._search_service_in_folder(
                    codenames, folder_id, max_items, cancel, recursive=recursive)
            else:
                results = self._search_service(codenames, max_items, cancel)
        else:
            if not folder_id:
                raise GDriveError(
                    tr("Enter a Google Drive folder, or put token.enc next to the app to search the whole drive."))
            entries = self.scan(folder_id, recursive=recursive,
                                max_items=1000, cancel=cancel)
            results = []
            for e in entries:
                if not name_matches_codename(e.get("name", ""), codenames):
                    continue
                item = dict(e)
                folder_parts = [p for p in (e.get("path") or "").split("/")[:-1] if p]
                item["path"] = "/".join(folder_parts)
                item["os_version"] = extract_os_version(folder_parts, e.get("name", ""))
                results.append(item)
            results = self._sort_found(results, codenames)

        if os_filters:
            wanted = {str(f).strip().lower() for f in os_filters if str(f).strip()}
            results = [e for e in results if (e.get("os_version") or "").lower() in wanted]
        return results[:max_items]

    # ── Truy vấn cha/con (để biết file có nằm trong thư mục gốc) ──
    def _get_meta(self, file_id):
        service = self._get_service()
        try:
            return service.files().get(
                fileId=file_id, fields="id,name,parents",
                supportsAllDrives=True).execute() or {}
        except Exception:
            return {}

    def _ancestor_names(self, file_id, root_id, max_depth=8):
        """Tên các thư mục từ con của ``root_id`` xuống tới ``file_id``.

        Trả về ``None`` nếu ``file_id`` không nằm trong cây của ``root_id``.
        """
        names = []
        current = file_id
        for _ in range(max_depth + 2):
            meta = self._get_meta(current)
            parents = meta.get("parents") or []
            if not parents:
                return None
            parent_id = parents[0]
            if parent_id == root_id:
                names.reverse()
                return names
            parent = self._get_meta(parent_id)
            if not parent:
                return None
            names.append(parent.get("name", ""))
            current = parent_id
        return None

    def _search_service_in_folder(self, codenames, folder_id, max_items, cancel, recursive=True):
        """Tìm ROM trong một cây thư mục Drive.

        Hỗ trợ cả ``CODENAME/*.zip``, ``CODENAME/OS3/*.zip`` và
        ``HyperOS/4/CODENAME/*.zip``; bỏ qua thư mục tiện ích ``Source``.
        """
        results = []
        seen = set()
        meta_cache = {}

        def add(entry, folder_parts):
            if entry["id"] in seen:
                return False
            seen.add(entry["id"])
            clean_parts = [p for p in folder_parts if p]
            item = dict(entry)
            item["path"] = "/".join(clean_parts)
            item["os_version"] = extract_os_version(clean_parts, entry.get("name", ""))
            results.append(item)
            return len(results) >= max_items

        def ancestors_of(file_id):
            """``_ancestor_names`` có cache theo lần tìm này."""
            if file_id not in meta_cache:
                meta_cache[file_id] = self._ancestor_names(file_id, folder_id)
            return meta_cache[file_id]

        for codename in codenames:
            safe = codename.replace("\\", "").replace("'", "")
            if not safe:
                continue
            found_folders = 0
            # 1. Thư mục mang tên codename → quét file nén & các thư mục ver OS bên trong
            folder_query = ("name contains '{0}' and mimeType = '{1}' and trashed = false"
                            .format(safe, API_FOLDER_MIME))
            page_token = None
            while True:
                if cancel and cancel():
                    return self._sort_found(results, codenames)
                data = self._service_list(folder_query, page_token, cancel)
                for f in data.get("files", []):
                    folder_entry = self._entry_from_service(f)
                    if not name_matches_codename(folder_entry["name"], codenames):
                        continue
                    ancestors = ancestors_of(folder_entry["id"])
                    if ancestors is None:
                        continue  # không thuộc thư mục ROM
                    found_folders += 1
                    sub_max_depth = 3 if recursive else 0
                    queue = [(folder_entry["id"], ancestors + [folder_entry["name"]], 0)]
                    visited_sub = set()
                    while queue and len(visited_sub) < 50:
                        if cancel and cancel():
                            return self._sort_found(results, codenames)
                        cur_id, cur_parts, depth = queue.pop(0)
                        if cur_id in visited_sub:
                            continue
                        visited_sub.add(cur_id)
                        try:
                            children = self.list_entries(cur_id)
                        except GDriveError:
                            continue
                        for child in children:
                            if child["is_folder"]:
                                if child["name"].strip().lower() in _IGNORED_ROM_SUBFOLDERS:
                                    continue
                                if depth < sub_max_depth and len(visited_sub) < 50:
                                    queue.append((child["id"], cur_parts + [child["name"]], depth + 1))
                            elif archive_kind(child["name"]):
                                if add(child, cur_parts):
                                    return self._sort_found(results, codenames)
                page_token = data.get("nextPageToken")
                if not page_token:
                    break

            # 2. Khi không tìm thấy file nào trong thư mục codename: tìm file nén tên chứa codename
            if found_folders and results:
                continue
            file_query = "name contains '{0}' and trashed = false".format(safe)
            page_token = None
            while True:
                if cancel and cancel():
                    return self._sort_found(results, codenames)
                data = self._service_list(file_query, page_token, cancel)
                for f in data.get("files", []):
                    entry = self._entry_from_service(f)
                    if entry["is_folder"] or not archive_kind(entry["name"]):
                        continue
                    if not name_matches_codename(entry["name"], codenames):
                        continue
                    ancestors = ancestors_of(entry["id"])
                    if ancestors is None:
                        continue
                    if add(entry, ancestors):
                        return self._sort_found(results, codenames)
                page_token = data.get("nextPageToken")
                if not page_token:
                    break

        return self._sort_found(results, codenames)

    @staticmethod
    def _sort_found(results, codenames):
        results.sort(key=lambda e: (
            (e.get("path") or "").lower(),
            (e.get("name") or "").lower(),
        ))
        results.sort(key=lambda e: e.get("modified") or "", reverse=True)
        results.sort(key=lambda e: (
            0 if _exact_codename(e.get("name", ""), codenames) else 1,
            _os_sort_key(e.get("os_version", "")),
        ))
        return results

    def _search_service(self, codenames, max_items, cancel):
        results = []
        seen = set()
        for codename in codenames:
            # 'contains' của Drive không phân biệt hoa thường; lọc chính xác lại sau
            safe = codename.replace("\\", "").replace("'", "")
            query = "name contains '{0}' and trashed = false".format(safe)
            page_token = None
            while len(results) < max_items:
                if cancel and cancel():
                    return results
                data = self._service_list(query, page_token, cancel)
                for f in data.get("files", []):
                    entry = self._entry_from_service(f)
                    if entry["is_folder"] or not archive_kind(entry["name"]):
                        continue
                    if not name_matches_codename(entry["name"], codenames):
                        continue
                    if entry["id"] in seen:
                        continue
                    seen.add(entry["id"])
                    entry["path"] = ""
                    entry["os_version"] = extract_os_version([], entry.get("name", ""))
                    results.append(entry)
                page_token = data.get("nextPageToken")
                if not page_token:
                    break
        results = self._sort_found(results, codenames)
        return results[:max_items]

    # ── Tải file ──────────────────────────────────────────────
    def download(self, file_id, dest_path, progress=None, status=None, cancel=None,
                 size=None, connections=None):
        """Tải file Drive về ``dest_path``; trả về đường dẫn đã ghi.

        File lớn được chia thành nhiều khoảng byte và tải song song trên nhiều
        kết nối để đạt tốc độ tối đa. Nếu server không cho Range thì tự lùi về
        tải một luồng.
        """
        os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
        url = "{0}/{1}".format(DRIVE_API, file_id)

        if self._has_token():
            for attempt in (1, 2):
                try:
                    return self._download_http(
                        self._session, url,
                        {"alt": "media", "supportsAllDrives": "true"},
                        dest_path, progress, status, cancel, size, connections,
                        auth=self._bearer())
                except DownloadCancelled:
                    raise
                except GDriveError as e:
                    # Access token bị Google từ chối (hết hạn/thu hồi) → refresh
                    # token rồi thử lại một lần.
                    if attempt == 1 and self._is_auth_error(e) and self._refresh_credentials():
                        continue
                    raise
            return dest_path

        if self.api_key:
            try:
                return self._download_http(
                    self._session, url,
                    {"alt": "media", "key": self.api_key, "supportsAllDrives": "true"},
                    dest_path, progress, status, cancel, size, connections)
            except DownloadCancelled:
                raise
            except GDriveError:
                pass  # API key hỏng nhưng file công khai → tải kiểu public

        return self._download_http(
            self._session, DRIVE_DOWNLOAD, self._public_params(file_id),
            dest_path, progress, status, cancel, size, connections)

    def _bearer(self):
        """Authorization header từ token.enc (refresh nếu đã hết hạn)."""
        creds = self._service_credentials()
        if not getattr(creds, "valid", True) and getattr(creds, "refresh_token", None):
            self._refresh_credentials()
        token = getattr(creds, "token", "")
        if not token:
            raise AuthError(tr("The Google Drive token is not usable. Create token.enc again."))
        return "Bearer {0}".format(token)

    @staticmethod
    def _is_auth_error(error):
        """Lỗi do access token bị từ chối (401 / invalid credentials)."""
        text = str(error).lower()
        return "401" in text or "invalid authentication" in text \
            or "invalid credentials" in text

    def _refresh_credentials(self):
        """Refresh access token bằng refresh_token. True nếu refresh thành công."""
        try:
            creds = self._service_credentials()
        except AuthError:
            return False
        if not getattr(creds, "refresh_token", None):
            return False
        try:
            from google.auth.transport.requests import Request
            creds.refresh(Request())
            return bool(getattr(creds, "token", ""))
        except Exception:
            return False

    def _new_session(self, auth=""):
        """Session riêng cho từng luồng tải (requests.Session không thread-safe)."""
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT})
        if auth:
            session.headers["Authorization"] = auth
        return session

    def _download_http(self, session, url, params, dest_path, progress, status,
                       cancel, size=None, connections=None, auth=""):
        # Tên .part riêng cho từng lần tải: nếu user huỷ rồi tải lại ngay,
        # luồng cũ đang dọn dẹp không xoá nhầm file của lần tải mới.
        part_path = "{0}.{1}.part".format(dest_path, uuid.uuid4().hex[:8])
        # Một cờ "dừng" dùng chung cho mọi luồng của lần tải này. Nhờ nó, khi
        # huỷ hoặc khi lùi về tải một luồng, không luồng cũ nào còn chạy tiếp
        # (trước đây luồng cũ vẫn ghi vào file .part hàng chục giây).
        kill = threading.Event()

        def want_stop():
            return kill.is_set() or bool(cancel and cancel())

        try:
            total = int(size or 0) or self._probe_total(session, url, params, auth)
            if want_stop():
                raise DownloadCancelled()
            conns = int(connections or PARALLEL_CONNECTIONS)
            if total >= PARALLEL_MIN_SIZE and conns > 1:
                try:
                    self._download_ranges(url, params, part_path, total,
                                          conns, progress, status, want_stop, auth)
                except _RangeUnsupported:
                    # Máy chủ trả cả file cho một Range request, phải tải một luồng.
                    kill.set()
                    _remove(part_path)
                    self._download_stream(session, url, params, part_path, total,
                                          progress, status, want_stop, auth)
                except DownloadCancelled:
                    kill.set()
                    raise
                except GDriveError:
                    # Lỗi thật (401, hết quota, file không công khai...): để
                    # lớp download() refresh token rồi thử lại, KHÔNG che thành
                    # "đã huỷ" và không lùi về tải một luồng.
                    kill.set()
                    _remove(part_path)
                    raise
                except Exception:
                    stopping = bool(cancel and cancel())
                    kill.set()
                    if stopping:
                        raise DownloadCancelled()
                    _remove(part_path)
                    self._download_stream(session, url, params, part_path, total,
                                          progress, status, want_stop, auth)
            else:
                self._download_stream(session, url, params, part_path, total,
                                      progress, status, want_stop, auth)

            got = os.path.getsize(part_path) if os.path.exists(part_path) else 0
            if total and got < total:
                raise GDriveError(tr("Download incomplete ({0}/{1} bytes).").format(
                    got, total))
            if os.path.exists(dest_path):
                os.remove(dest_path)
            os.replace(part_path, dest_path)
            if progress:
                progress(100)
            return dest_path
        except DownloadCancelled:
            kill.set()
            _remove(part_path)
            raise
        except GDriveError:
            kill.set()
            _remove(part_path)
            raise
        except Exception as e:
            kill.set()
            _remove(part_path)
            raise GDriveError(self._friendly_error(e))

    def _open_stream(self, session, url, params, headers=None):
        """GET d?ng stream, ch?n response HTML (trang x?c nh?n/ l?i)."""
        headers = dict(headers or {})
        try:
            response = session.get(url, params=params, headers=headers,
                                   stream=True, timeout=DOWNLOAD_TIMEOUT)
        except requests.RequestException as e:
            raise GDriveError(tr("Google Drive connection error: {0}").format(e))
        ctype = (response.headers.get("Content-Type") or "").lower()
        if "text/html" in ctype:
            response.close()
            raise GDriveError(
                tr("Google Drive did not return the file. Check that the file is shared "
                   "publicly and the download quota is not exceeded."))
        if response.status_code not in (200, 206):
            code = response.status_code
            response.close()
            raise GDriveError(tr("Google Drive download failed (HTTP {0}).").format(code))
        return response

    def _probe_total(self, session, url, params, auth=""):
        """L?y t?ng dung l??ng b?ng m?t request Range 1 byte."""
        headers = {"Range": "bytes=0-0"}
        if auth:
            headers["Authorization"] = auth
        try:
            response = self._open_stream(session, url, params, headers=headers)
        except GDriveError:
            return 0
        try:
            if response.status_code == 206:
                m = _CONTENT_RANGE_RE.search(response.headers.get("Content-Range") or "")
                if m:
                    return int(m.group(1))
            length = response.headers.get("Content-Length")
            return int(length) if str(length).isdigit() else 0
        finally:
            response.close()

    @staticmethod
    def _auth_headers(auth, extra=None):
        headers = dict(extra or {})
        if auth:
            headers["Authorization"] = auth
        return headers

    def _download_stream(self, session, url, params, part_path, total,
                         progress, status, cancel, auth=""):
        """T?i m?t lu?ng (file nh? ho?c khi server kh?ng h? tr? Range)."""
        if cancel and cancel():
            raise DownloadCancelled()
        response = self._open_stream(session, url, params,
                                     headers=self._auth_headers(auth))
        # Watchdog: huỷ giữa chừng phải cắt socket ngay, không đợi read-timeout
        finished = threading.Event()

        def watch():
            while not finished.wait(0.2):
                if cancel and cancel():
                    _abort_response(response)
                    return

        threading.Thread(target=watch, daemon=True,
                         name="ntflash-stream-cancel").start()
        try:
            total = total or int(response.headers.get("Content-Length") or 0)
            reporter = _ProgressReporter(progress, status, total)
            with open(part_path, "wb") as out:
                try:
                    for chunk in response.iter_content(STREAM_CHUNK):
                        if cancel and cancel():
                            raise DownloadCancelled()
                        if not chunk:
                            continue
                        out.write(chunk)
                        reporter.add(len(chunk))
                except requests.RequestException:
                    if cancel and cancel():
                        raise DownloadCancelled()
                    raise GDriveError(tr("The download was interrupted by the network."))
        finally:
            finished.set()
            _abort_response(response)
        if total and status:
            status(total, total)

    def _download_ranges(self, url, params, part_path, total, conns,
                         progress, status, cancel, auth=""):
        """Chia file th?nh ``conns`` kho?ng byte, m?i k?t n?i t?i m?t kho?ng."""
        seg = max(total // conns, 1)
        ranges = []
        for i in range(conns):
            start = i * seg
            end = total - 1 if i == conns - 1 else start + seg - 1
            if start <= end:
                ranges.append((start, end))
        if len(ranges) < 2:
            self._download_stream(self._new_session(auth), url, params, part_path,
                                  total, progress, status, cancel, auth)
            return

        # Tạo file rỗng, KHÔNG truncate(total): trên NTFS lệnh truncate vào
        # 9.5 GB sẽ ghi đầy zero và treo app vài chục giây (đó là lý do bấm
        # Tải xong không thấy phản ứng gì). Mỗi luồng tự seek tới offset của
        # mình rồi ghi, phần chưa tải để trống.
        with open(part_path, "wb"):
            pass
        _set_sparse(part_path)

        reporter = _ProgressReporter(progress, status, total)
        errors = []
        stop = threading.Event()

        # Mọi response đang mở: huỷ sẽ đóng ngay, thread không phải chờ timeout.
        pending = []
        pending_lock = threading.Lock()

        def register(response):
            with pending_lock:
                pending.append(response)

        def unregister(response):
            with pending_lock:
                if response in pending:
                    pending.remove(response)

        def close_pending():
            with pending_lock:
                items = list(pending)
                pending.clear()
            for response in items:
                _abort_response(response)

        def should_stop():
            return stop.is_set() or bool(cancel and cancel())

        def worker(start, end):
            pos = start
            session = self._new_session(auth)
            failures = 0
            try:
                while pos <= end:
                    if should_stop():
                        return
                    try:
                        response = self._open_stream(
                            session, url, params,
                            headers={"Range": "bytes={0}-{1}".format(pos, end)})
                    except GDriveError as exc:
                        if should_stop():
                            return
                        if self._is_auth_error(exc):
                            # Token hết hạn: thử lại vô ích, để download()
                            # refresh rồi chạy lại từ đầu.
                            raise
                        failures += 1
                        if failures > 6:
                            raise
                        stop.wait(min(failures, 3))
                        continue
                    if response.status_code == 200 and (start, end) != (0, total - 1):
                        response.close()
                        raise _RangeUnsupported()
                    register(response)
                    try:
                        out = open(part_path, "r+b")
                        try:
                            out.seek(pos)
                            try:
                                for chunk in response.iter_content(RANGE_CHUNK):
                                    if should_stop():
                                        return
                                    if not chunk:
                                        continue
                                    out.write(chunk)
                                    pos += len(chunk)
                                    reporter.add(len(chunk))
                            except requests.RequestException:
                                # Mạng chập chờn (hoặc socket bị huỷ): nối
                                # tiếp đúng chỗ đã dừng bằng Range mới.
                                if should_stop():
                                    return
                                failures += 1
                                if failures > 8:
                                    raise
                                stop.wait(min(failures, 3))
                        finally:
                            out.close()
                    finally:
                        unregister(response)
                        response.close()
            except DownloadCancelled:
                stop.set()
            except _RangeUnsupported as e:
                errors.append(e)
                stop.set()
            except Exception as e:  # noqa: BLE001 - gom m?i l?i m?ng/? ??a
                errors.append(e)
                stop.set()
            finally:
                session.close()

        threads = [threading.Thread(target=worker, args=r, daemon=True) for r in ranges]
        for t in threads:
            t.start()

        cancelled = False
        while any(t.is_alive() for t in threads):
            if cancel and cancel():
                cancelled = True
                stop.set()
                close_pending()
                break
            stop.wait(0.1)

        # Không chờ thread ở đây: chúng tự thấy cờ dừng ở vòng lặp kế tiếp
        # (tối đa một RANGE_CHUNK hoặc một read-timeout). File .part được dọn
        # bởi cleanup_partials()/thread nền khi handle đã nhả.
        if cancelled:
            raise DownloadCancelled()

        deadline = time.monotonic() + 15
        for t in threads:
            t.join(timeout=max(deadline - time.monotonic(), 0.1))

        if errors:
            raise errors[0]
        if reporter.done < total:
            raise GDriveError(tr("Download incomplete ({0}/{1} bytes).").format(
                reporter.done, total))
        if status:
            status(total, total)

    def _public_params(self, file_id):
        """Tham số tải file công khai, đã vượt trang xác nhận nếu có."""
        params = {"id": file_id, "export": "download", "confirm": "t"}
        response = self._session.get(
            DRIVE_DOWNLOAD, params=params, stream=True, timeout=REQUEST_TIMEOUT)
        ctype = (response.headers.get("Content-Type") or "").lower()
        if "text/html" not in ctype:
            response.close()
            return params
        # File lớn: Google trả trang xác nhận thay vì nội dung
        text = response.text
        response.close()
        confirm = re.search(_FORM_VALUE_TMPL.format("confirm"), text, re.IGNORECASE)
        uuid_match = re.search(_FORM_VALUE_TMPL.format("uuid"), text, re.IGNORECASE)
        params["confirm"] = confirm.group(1) if confirm else "t"
        if uuid_match:
            params["uuid"] = uuid_match.group(1)
        return params


def _exact_codename(name, codenames):
    """Tên file có token trùng đúng codename (ưu tiên khi sắp xếp kết quả)."""
    tokens = set(t for t in _TOKEN_SPLIT_RE.split((name or "").lower()) if t)
    return any(_norm_codename(c) in tokens for c in codenames)


def _remove(path):
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def _set_sparse(path):
    """B?t thu?c t?nh sparse cho file .part (Windows).

    Ghi t?i offset xa tr?n NTFS bu?c h? ?i?u h?nh ghi b? to?n b? v?ng tr?ng
    b?ng zero ? v?i file 9.5 GB, ?? l? h?ng GB I/O v? l? l? do thread t?i
    "kh?ng ph?n h?i" khi b?m Hu?. File sparse bi?n c?c v?ng tr?ng th?nh l?
    (hole) n?n vi?c ghi r? v? t?c th?.
    """
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel32.CreateFileW
        create.restype = wintypes.HANDLE
        create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                           wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                           wintypes.HANDLE]
        handle = create(path, 0x40000000, 0x00000001 | 0x00000002, None, 3, 0, None)
        if handle in (None, wintypes.HANDLE(-1).value):
            return
        try:
            returned = wintypes.DWORD(0)
            FSCTL_SET_SPARSE = 0x000900C4
            kernel32.DeviceIoControl(handle, FSCTL_SET_SPARSE, None, 0, None, 0,
                                     ctypes.byref(returned), None)
        finally:
            kernel32.CloseHandle(handle)
    except Exception:  # noqa: BLE001 - ch? l? t?i ?u, kh?ng ???c l?m h?ng t?i
        pass


def _abort_response(response):
    """Cắt ngay một response đang được thread khác đọc.

    ``response.close()`` thôi là chưa đủ: thread đang kẹt trong
    ``iter_content`` vẫn ngồi chờ socket tới hết read-timeout (10 s). Phải
    ``shutdown`` socket thật thì read mới bật ra ngay.
    """
    raw = getattr(response, "raw", None)
    sock = None
    for path in (("_fp", "fp", "raw", "_sock"), ("_connection", "sock")):
        node = raw
        for attr in path:
            node = getattr(node, attr, None)
            if node is None:
                break
        if node is not None:
            sock = node
            break
    if sock is not None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    try:
        if raw is not None:
            raw.close()
    except Exception:  # noqa: BLE001 - best effort
        pass
    try:
        response.close()
    except Exception:  # noqa: BLE001 - best effort
        pass


# ══════════════════════════════════════════════════════════════
#  WORKERS (chạy nền, không treo UI)
# ══════════════════════════════════════════════════════════════
class GDriveScanWorker(WorkerThread):
    """Quét toàn bộ file nén trong thư mục Drive."""

    done_signal = signal(list)
    error_signal = signal(str)

    def __init__(self, client, folder_id, recursive=True, parent=None):
        super().__init__(parent)
        self.client = client
        self.folder_id = folder_id
        self.recursive = recursive
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            entries = self.client.scan(
                self.folder_id, recursive=self.recursive,
                cancel=lambda: self._cancelled)
            if not self._cancelled:
                self.done_signal.emit(entries)
        except Exception as e:
            if not self._cancelled:
                self.error_signal.emit(str(e))


class GDriveSearchWorker(WorkerThread):
    """Tìm ROM khớp codename (dùng token.pickle hoặc thư mục public)."""

    done_signal = signal(list)
    error_signal = signal(str)

    def __init__(self, client, codenames, folder_id="", recursive=True, os_filters=None, parent=None):
        super().__init__(parent)
        self.client = client
        self.codenames = codenames
        self.folder_id = folder_id
        self.recursive = recursive
        self.os_filters = os_filters
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            entries = self.client.search_roms(
                self.codenames, folder_id=self.folder_id,
                recursive=self.recursive, cancel=lambda: self._cancelled,
                os_filters=self.os_filters)
            if not self._cancelled:
                self.done_signal.emit(entries)
        except Exception as e:
            if not self._cancelled:
                self.error_signal.emit(str(e))


class GDriveDownloadWorker(WorkerThread):
    """Tải ROM rồi giải nén (.zip/.7z/.tar.*)."""

    progress_signal = signal(int)
    status_signal = signal(str)
    speed_signal = signal(str)
    log_signal = signal(str)
    finished_signal = signal(bool, str)  # (ok, config_path | folder | error)

    def __init__(self, client, entry, dest_root, extract=True, parent=None):
        super().__init__(parent)
        self.client = client
        self.entry = entry
        self.dest_root = dest_root
        self.extract = extract
        self._cancelled = False
        self._extract_dir = ""
        self.file_path = ""
        self.part_path = ""

    def cancel(self):
        self._cancelled = True

    def _is_cancelled(self):
        return self._cancelled

    def run(self):
        name = safe_filename(self.entry.get("name") or "rom.zip")
        file_path = os.path.join(self.dest_root, name)
        self.file_path = file_path
        ok = False
        payload = ""
        try:
            os.makedirs(self.dest_root, exist_ok=True)
            self.status_signal.emit(tr("Connecting to Google Drive..."))
            self.log_signal.emit(tr("Downloading {0}...").format(name))

            meter = _SpeedMeter()

            def on_status(downloaded, total):
                speed = meter.speed(downloaded)
                if total:
                    text = "{0} / {1}".format(human_size(downloaded), human_size(total))
                    eta = meter.eta(downloaded, total)
                    if eta:
                        text += "  ·  {0}".format(tr("{0} left").format(eta))
                else:
                    text = human_size(downloaded)
                if speed:
                    text += "  ·  {0}".format(human_speed(speed))
                self.status_signal.emit(text)
                self.speed_signal.emit(human_speed(speed))

            self.client.download(
                self.entry["id"], file_path,
                progress=self.progress_signal.emit,
                status=on_status, cancel=self._is_cancelled,
                size=self.entry.get("size"))
            self.log_signal.emit(tr("Downloaded {0}").format(file_path))

            if not self.extract or not archive_kind(name):
                ok, payload = True, file_path
                return

            self._extract_dir = unique_dir(
                os.path.join(self.dest_root, archive_stem(name)))
            self.status_signal.emit(tr("Extracting {0}...").format(name))
            self.progress_signal.emit(0)
            extract_archive(file_path, self._extract_dir,
                            progress=self.progress_signal.emit,
                            cancel=self._is_cancelled,
                            status=self.status_signal.emit)
            self.log_signal.emit(tr("Extracted to {0}").format(self._extract_dir))
            config = find_install_config(self._extract_dir)
            if config:
                self.log_signal.emit(tr("Found config: {0}").format(config))
                ok, payload = True, config
            else:
                self.log_signal.emit(tr("No .install config found after extraction."))
                ok, payload = True, self._extract_dir
        except DownloadCancelled:
            ok, payload = False, tr("Cancelled by user.")
        except Exception as e:
            ok, payload = False, str(e)
        finally:
            # Luôn phát đúng một tín hiệu kết thúc, kể cả khi bị huỷ hay lỗi,
            # nếu không UI sẽ mắc kẹt ở trạng thái "đang bận".
            if not ok:
                self._cleanup()
                self.cleanup_partials()
            self.speed_signal.emit("")
            self.finished_signal.emit(ok, payload)

    def cleanup_partials(self):
        """Xoá mọi file tạm ``<tên rom>.<id>.part`` của lần tải này.

        Windows có thể còn giữ handle vài trăm ms sau khi thread đóng file →
        thử lại vài lần trước khi bỏ qua.
        """
        if not self.file_path:
            return
        folder = os.path.dirname(self.file_path)
        base = os.path.basename(self.file_path)
        for attempt in range(4):
            try:
                names = os.listdir(folder)
            except OSError:
                return
            left = [entry for entry in names
                    if entry.startswith(base + ".") and entry.endswith(".part")]
            if not left:
                return
            for entry in left:
                _remove(os.path.join(folder, entry))
            if attempt < 3:
                time.sleep(0.2)
        self._schedule_partial_cleanup()

    def _schedule_partial_cleanup(self):
        """Thread nền kiên trì xoá file .part cho tới khi xoá được.

        Khi huỷ, một vài luồng tải có thể còn kẹt trong socket và giữ file
        thêm vài chục giây. Không thể chặn UI chờ chúng, nên để một thread nền
        dọn sau. Chỉ nhắm đúng những file đang tồn tại lúc này — lần tải mới
        dùng tên .part khác nên không bị xoá nhầm.
        """
        if not self.file_path:
            return
        folder = os.path.dirname(self.file_path)
        base = os.path.basename(self.file_path)
        try:
            targets = [entry for entry in os.listdir(folder)
                       if entry.startswith(base + ".") and entry.endswith(".part")]
        except OSError:
            return
        if not targets:
            return

        def run():
            deadline = time.monotonic() + 300
            while targets and time.monotonic() < deadline:
                for entry in list(targets):
                    path = os.path.join(folder, entry)
                    if not os.path.exists(path):
                        targets.remove(entry)
                        continue
                    try:
                        os.remove(path)
                        targets.remove(entry)
                    except OSError:
                        pass
                if targets:
                    time.sleep(1.0)

        threading.Thread(target=run, daemon=True,
                         name="ntflash-partial-cleanup").start()

    def _cleanup(self):
        if self._extract_dir:
            shutil.rmtree(self._extract_dir, ignore_errors=True)
            self._extract_dir = ""
