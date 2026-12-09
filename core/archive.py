"""Giải nén ROM: .zip, .7z (py7zr hoặc 7-Zip), .tar.* — an toàn và có tiến trình.

Dùng chung cho Dashboard (kéo thả file ROM) và trang ROM Library.
"""
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import zipfile

from core.events import WorkerThread, signal

from core.adb_fastboot import get_startup_info
from core.translator import tr

# Định dạng file ROM nén được hỗ trợ
ZIP_EXTENSIONS = (".zip",)
SEVEN_ZIP_EXTENSIONS = (".7z",)
TAR_EXTENSIONS = (".tar", ".tgz", ".tbz2", ".txz", ".tar.gz", ".tar.bz2", ".tar.xz")
ARCHIVE_EXTENSIONS = ZIP_EXTENSIONS + SEVEN_ZIP_EXTENSIONS + TAR_EXTENSIONS

# Tên file .install và các thư mục ROM quen thuộc
CONFIG_EXTENSION = ".install"
ROM_SUBDIRS = {"firmware": ("firmware", "firmware-update"),
               "images": ("images",),
               "system": ("system",)}

CHUNK_SIZE = 1024 * 1024


class ArchiveError(Exception):
    """Lỗi khi giải nén."""


class DownloadCancelled(Exception):
    """Người dùng bấm huỷ giữa lúc tải/giải nén."""


# ══════════════════════════════════════════════════════════════
#  NHẬN DIỆN ĐỊNH DẠNG
# ══════════════════════════════════════════════════════════════
def archive_kind(path):
    """Trả về 'zip' | '7z' | 'tar' | '' cho đường dẫn file."""
    low = (path or "").lower()
    if low.endswith(ZIP_EXTENSIONS):
        return "zip"
    if low.endswith(SEVEN_ZIP_EXTENSIONS):
        return "7z"
    if low.endswith(TAR_EXTENSIONS):
        return "tar"
    return ""


def is_archive(path):
    return bool(archive_kind(path))


def archive_stem(path):
    """Bỏ phần đuôi nén: 'rom.zip' → 'rom', 'rom.tar.gz' → 'rom'."""
    name = os.path.basename(path or "")
    low = name.lower()
    for ext in sorted(ARCHIVE_EXTENSIONS, key=len, reverse=True):
        if low.endswith(ext):
            return name[: -len(ext)]
    return os.path.splitext(name)[0]


def app_dir():
    """Thư mục chứa app (khác nhau giữa chạy source và PyInstaller)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def find_7z():
    """Tìm 7-Zip: bundled cạnh app trước, rồi tới PATH."""
    names = ("7z.exe", "7za.exe", "7zr.exe") if sys.platform == "win32" else \
            ("7z", "7za", "7zr", "7zz")
    for base in (app_dir(), os.path.join(app_dir(), "7zip")):
        for n in names:
            p = os.path.join(base, n)
            if os.path.isfile(p):
                return p
    for n in ("7z", "7za", "7zr", "7zz"):
        p = shutil.which(n)
        if p:
            return p
    return ""


def has_7z_support():
    """Có thể giải nén .7z không (py7zr hoặc binary 7-Zip)."""
    try:
        import py7zr  # noqa: F401
        return True
    except Exception:
        return bool(find_7z())


# ══════════════════════════════════════════════════════════════
#  TIỆN ÍCH ĐƯỜNG DẪN
# ══════════════════════════════════════════════════════════════
def safe_target(root, name):
    """Chặn zip-slip: mọi file phải nằm trong thư mục đích."""
    target = os.path.abspath(os.path.join(root, name))
    if target == root or target.startswith(root + os.sep):
        return target
    raise ArchiveError(tr("Blocked unsafe path in archive: {0}").format(name))


def unique_dir(path):
    """Tránh ghi đè thư mục giải nén của lần trước."""
    if not os.path.exists(path):
        return path
    for i in range(1, 1000):
        candidate = "{0} ({1})".format(path, i)
        if not os.path.exists(candidate):
            return candidate
    return "{0} ({1})".format(path, int(time.time()))


def safe_filename(name):
    """Bỏ ký tự Windows không cho phép trong tên file."""
    name = os.path.basename((name or "").replace("\\", "/"))
    name = re.sub(r'[<>:"|?*]', "_", name).strip().rstrip(".")
    return name or "rom.zip"


def find_install_config(root, max_depth=5):
    """Tìm file .install trong cây thư mục vừa giải nén.

    ROM thường bọc thêm một hai lớp thư mục, nên phải quét đệ quy. File ở
    tầng nông nhất (đường dẫn ngắn nhất) được ưu tiên.
    """
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        return ""
    found = []
    for base, dirs, files in os.walk(root):
        depth = os.path.relpath(base, root).count(os.sep)
        if base != root:
            depth += 1
        if depth >= max_depth:
            dirs[:] = []
        # Bỏ thư mục rác của macOS và thư mục ẩn
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__MACOSX"]
        for f in files:
            if f.lower().endswith(CONFIG_EXTENSION):
                found.append(os.path.join(base, f))
    if not found:
        return ""
    found.sort(key=lambda p: (p.count(os.sep), len(p)))
    return found[0]


def guess_rom_dirs(root):
    """Đoán các thư mục con firmware/images/system của ROM đã giải nén."""
    rom_dirs = {"directory": root}
    try:
        for name in os.listdir(root):
            full = os.path.join(root, name)
            if not os.path.isdir(full):
                continue
            low = name.lower()
            for key, aliases in ROM_SUBDIRS.items():
                if low in aliases:
                    rom_dirs[key] = full
    except OSError:
        pass
    return rom_dirs


# ══════════════════════════════════════════════════════════════
#  GIẢI NÉN
# ══════════════════════════════════════════════════════════════
def extract_archive(archive_path, dest_dir, progress=None, cancel=None, status=None):
    """Giải nén file nén vào ``dest_dir``; trả về thư mục đích."""
    kind = archive_kind(archive_path)
    if not kind:
        raise ArchiveError(tr("Unsupported archive format: {0}").format(
            os.path.basename(archive_path)))
    os.makedirs(dest_dir, exist_ok=True)
    if kind == "zip":
        return _extract_zip(archive_path, dest_dir, progress, cancel)
    if kind == "7z":
        return _extract_7z(archive_path, dest_dir, progress, cancel, status)
    return _extract_tar(archive_path, dest_dir, progress, cancel)


def _check_cancel(cancel):
    if cancel and cancel():
        raise DownloadCancelled()


def _extract_zip(zip_path, dest_dir, progress, cancel):
    root = os.path.abspath(dest_dir)
    with zipfile.ZipFile(zip_path, "r") as zf:
        members = [m for m in zf.infolist()
                   if not m.filename.startswith("__MACOSX")]
        total = sum(m.file_size for m in members if not m.is_dir()) or 1
        done = 0
        for member in members:
            _check_cancel(cancel)
            target = safe_target(root, member.filename)
            if member.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with zf.open(member) as src, open(target, "wb") as dst:
                while True:
                    _check_cancel(cancel)
                    chunk = src.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    dst.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(min(int(done * 100 / total), 99))
        if progress:
            progress(100)
    return root


def _extract_tar(tar_path, dest_dir, progress, cancel):
    root = os.path.abspath(dest_dir)
    with tarfile.open(tar_path, "r:*") as tf:
        members = [m for m in tf.getmembers()
                   if not m.name.startswith("__MACOSX")]
        total = sum(m.size for m in members if m.isfile()) or 1
        done = 0
        for member in members:
            _check_cancel(cancel)
            target = safe_target(root, member.name)
            if member.isdir():
                os.makedirs(target, exist_ok=True)
                continue
            if not member.isfile():
                # Bỏ symlink/hardlink/device node cho an toàn
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            src = tf.extractfile(member)
            if src is None:
                continue
            with src, open(target, "wb") as dst:
                while True:
                    _check_cancel(cancel)
                    chunk = src.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    dst.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(min(int(done * 100 / total), 99))
        if progress:
            progress(100)
    return root


def _extract_7z(path, dest_dir, progress, cancel, status):
    root = os.path.abspath(dest_dir)
    try:
        import py7zr
    except Exception:
        py7zr = None

    if py7zr is not None:
        try:
            with py7zr.SevenZipFile(path, "r") as zf:
                names = zf.getnames()
                for name in names:
                    safe_target(root, name)
                if status:
                    status(tr("Extracting {0} files...").format(len(names)))
                zf.extractall(path=root)
            if progress:
                progress(100)
            return root
        except DownloadCancelled:
            raise
        except ArchiveError:
            raise
        except Exception as e:
            # py7zr lỗi (định dạng mới, file hỏng...) → thử binary 7-Zip
            if not find_7z():
                raise ArchiveError(tr("Cannot extract .7z: {0}").format(e))

    exe = find_7z()
    if not exe:
        raise ArchiveError(
            tr("Extracting .7z requires py7zr or 7-Zip. Install py7zr (pip install py7zr) "
               "or put 7z.exe next to the app."))

    if status:
        status(tr("Extracting with 7-Zip..."))
    cmd = [exe, "x", path, "-o" + root, "-y", "-bso0", "-bsp0"]
    proc = subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="ignore",
        startupinfo=get_startup_info())
    try:
        while proc.poll() is None:
            if cancel and cancel():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except Exception:
                    proc.kill()
                raise DownloadCancelled()
            time.sleep(0.2)
    finally:
        if proc.poll() is None:
            proc.kill()
    err = (proc.stderr.read() if proc.stderr else "") or ""
    if proc.returncode not in (0, 1):
        raise ArchiveError(tr("7-Zip failed (code {0}): {1}").format(
            proc.returncode, err.strip()[:300]))
    if progress:
        progress(100)
    return root


def extract_to_working_dir(archive_path, dest_root=None):
    """Giải nén cạnh file gốc (hoặc vào ``dest_root``) và trả về thư mục đích."""
    if not dest_root:
        dest_root = os.path.dirname(os.path.abspath(archive_path))
    target = unique_dir(os.path.join(dest_root, archive_stem(archive_path)))
    extract_archive(archive_path, target)
    return target


# ══════════════════════════════════════════════════════════════
#  WORKER CHO UI
# ══════════════════════════════════════════════════════════════
class ArchiveExtractWorker(WorkerThread):
    """Giải nén file ROM trong thread nền, trả về .install hoặc thư mục ROM."""

    progress_signal = signal(int)
    status_signal = signal(str)
    log_signal = signal(str)
    # (ok, đường dẫn .install | thư mục ROM | thông báo lỗi)
    finished_signal = signal(bool, str)

    def __init__(self, archive_path, dest_root=None, parent=None):
        super().__init__(parent)
        self.archive_path = archive_path
        self.dest_root = dest_root or os.path.dirname(os.path.abspath(archive_path))
        self._cancelled = False
        self.extract_dir = ""

    def cancel(self):
        self._cancelled = True

    def run(self):
        name = os.path.basename(self.archive_path)
        try:
            self.extract_dir = unique_dir(
                os.path.join(self.dest_root, archive_stem(self.archive_path)))
            self.status_signal.emit(tr("Extracting {0}...").format(name))
            extract_archive(
                self.archive_path, self.extract_dir,
                progress=self.progress_signal.emit,
                cancel=lambda: self._cancelled,
                status=self.status_signal.emit)
            self.log_signal.emit(tr("Extracted to {0}").format(self.extract_dir))
            config = find_install_config(self.extract_dir)
            if config:
                self.log_signal.emit(tr("Found config: {0}").format(config))
                self.finished_signal.emit(True, config)
            else:
                self.log_signal.emit(tr("No .install config found after extraction."))
                self.finished_signal.emit(True, self.extract_dir)
        except DownloadCancelled:
            self._cleanup()
            self.finished_signal.emit(False, tr("Cancelled by user."))
        except Exception as e:
            self._cleanup()
            self.finished_signal.emit(False, str(e))

    def _cleanup(self):
        if self.extract_dir:
            shutil.rmtree(self.extract_dir, ignore_errors=True)
