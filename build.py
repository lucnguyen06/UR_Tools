#!/usr/bin/env python3
"""
UR Tools — Build Script (Cross-platform)
================================================
Đóng gói ứng dụng PyWebView + Web UI thành file thực thi cho Windows, Linux, macOS.

Cách dùng:
    python build.py              # Build mặc định (one-folder)
    python build.py --onefile    # Build thành 1 file duy nhất
    python build.py --clean      # Xóa thư mục build cũ trước khi build
    python build.py --token PATH # Nhúng token.enc ở đường dẫn khác

Đăng nhập Google Drive:
    ``token.enc`` được nhúng thẳng vào trong app (--add-data) nên người dùng
    cuối không thấy file token rời bên cạnh .exe. Nguồn token lấy theo thứ tự:
    ``--token`` → biến môi trường ``NTFLASH_TOKEN`` → ``token.enc`` trong
    project → tự mã hoá ``token.pickle``.
"""

import os
import shutil
import subprocess
import sys


# ── Cấu hình ──
APP_NAME = "URTools"
ENTRY = "app.py"
ICON_WIN = "logo.ico"
ICON_MAC = None
VERSION = "2.0.0"

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(ROOT, "dist")
BUILD_DIR = os.path.join(ROOT, "build")
WEB_DIST = os.path.join(ROOT, "web", "dist")

TOKEN_NAME = "token.enc"
TOKEN_PLAIN = "token.pickle"


def get_os():
    s = sys.platform
    if s == "win32":
        return "windows"
    if s == "darwin":
        return "macos"
    return "linux"


def prepare_token(explicit=""):
    """Chuẩn bị ``token.enc`` để nhúng vào app."""
    candidates = []
    if explicit:
        candidates.append(explicit)
    env_path = os.environ.get("NTFLASH_TOKEN", "").strip()
    if env_path:
        candidates.append(env_path)
    candidates.append(os.path.join(ROOT, TOKEN_NAME))

    src = ""
    for path in candidates:
        if path and os.path.isfile(path):
            src = os.path.abspath(path)
            break

    if not src:
        plain = os.path.join(ROOT, TOKEN_PLAIN)
        if os.path.isfile(plain):
            try:
                from core.tokenstore import encrypt_file

                src = encrypt_file(plain, os.path.join(ROOT, TOKEN_NAME))
                print("🔐  Encrypted token.pickle -> token.enc")
            except Exception as e:
                print(f"⚠  Cannot encrypt token.pickle: {e}")
                return ""

    if not src:
        print(
            "⚠  Không tìm thấy token.enc / token.pickle — bản build sẽ KHÔNG có "
            "sẵn đăng nhập Google Drive."
        )
        return ""

    try:
        from core.tokenstore import MAGIC, encrypt_file

        with open(src, "rb") as f:
            head = f.read(len(MAGIC))
        if head != MAGIC:
            src = encrypt_file(src, os.path.join(ROOT, TOKEN_NAME))
            print("🔐  Encrypted token (plain) -> token.enc")
    except Exception as e:
        print(f"⚠  Cannot verify token.enc: {e}")
        return ""

    print(f"🔑  Nhúng {os.path.basename(src)} vào app ({os.path.getsize(src)} bytes)")
    return src


def build_command(onefile=False, token_path=""):
    """Tạo câu lệnh PyInstaller."""
    os_name = get_os()
    sep = ";" if os_name == "windows" else ":"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--name",
        APP_NAME,
        "--distpath",
        DIST_DIR,
        "--workpath",
        BUILD_DIR,
    ]

    cmd.append("--onefile" if onefile else "--onedir")

    if os_name == "windows":
        cmd.append("--noconsole")
    elif os_name == "macos":
        cmd.append("--windowed")

    if os_name == "windows" and ICON_WIN and os.path.isfile(os.path.join(ROOT, ICON_WIN)):
        cmd += ["--icon", os.path.join(ROOT, ICON_WIN)]
    elif os_name == "macos" and ICON_MAC and os.path.isfile(os.path.join(ROOT, ICON_MAC)):
        cmd += ["--icon", os.path.join(ROOT, ICON_MAC)]

    # ── Web UI offline bundle ──
    if os.path.isdir(WEB_DIST):
        cmd += ["--add-data", f"{WEB_DIST}{sep}web/dist"]
    else:
        print("✖  Thiếu thư mục web/dist. Chạy 'npm.cmd run build' trong thư mục web/ trước.")
        sys.exit(1)

    # ── Logo assets ──
    for asset in ("logo.ico", "logo.png", "logo.svg"):
        asset_path = os.path.join(ROOT, asset)
        if os.path.isfile(asset_path):
            cmd += ["--add-data", f"{asset_path}{sep}."]

    # ── Nhúng token Google Drive ──
    if token_path and os.path.isfile(token_path):
        cmd += ["--add-data", f"{token_path}{sep}."]

    hidden = [
        "webview",
        "webview.platforms.winforms",
        "webview.platforms.edgechromium",
        "bottle",
        "proxy_tools",
        "clr",
        "clr_loader",
        "pythonnet",
        "edlclient",
        "edlclient.Library.sahara",
        "edlclient.Library.firehose",
        "edlclient.Library.Connection.usblib",
        "usb",
        "usb.core",
        "usb.backend",
        "serial",
        "googleapiclient",
        "googleapiclient.discovery",
        "googleapiclient.http",
        "google.auth",
        "google.auth.transport.requests",
        "google.oauth2.credentials",
        "google_auth_httplib2",
        "py7zr",
        "cryptography",
        "cryptography.fernet",
    ]
    for h in hidden:
        cmd += ["--hidden-import", h]

    excludes = [
        "PyQt6",
        "qfluentwidgets",
        "tkinter",
        "unittest",
        "pydoc",
        "doctest",
        "lib2to3",
        "matplotlib",
        "numpy",
        "pandas",
        "scipy",
    ]
    for e in excludes:
        cmd += ["--exclude-module", e]

    cmd.append(os.path.join(ROOT, ENTRY))
    return cmd


def clean():
    """Xóa thư mục build/dist cũ."""
    for d in (BUILD_DIR, DIST_DIR):
        if os.path.exists(d):
            print(f"🗑  Xóa {d}")
            shutil.rmtree(d)
    spec = os.path.join(ROOT, f"{APP_NAME}.spec")
    if os.path.exists(spec):
        os.remove(spec)


def copy_extras():
    """Copy các file cần thiết vào thư mục dist sau khi build."""
    output_dir = os.path.join(DIST_DIR, APP_NAME)
    if not os.path.isdir(output_dir):
        output_dir = DIST_DIR

    config_src = os.path.join(ROOT, "config.json")
    if os.path.isfile(config_src):
        shutil.copy2(config_src, os.path.join(output_dir, "config.json"))
        print("📄  Copied config.json")

    pt_src = os.path.join(ROOT, "platform-tools")
    pt_dst = os.path.join(output_dir, "platform-tools")
    if os.path.isdir(pt_src) and not os.path.isdir(pt_dst):
        shutil.copytree(pt_src, pt_dst)
        print("📁  Copied platform-tools/")

    sc_src = os.path.join(ROOT, "scrcpy")
    sc_dst = os.path.join(output_dir, "scrcpy")
    if os.path.isdir(sc_src) and not os.path.isdir(sc_dst):
        shutil.copytree(sc_src, sc_dst)
        print("📁  Copied scrcpy/")

    for name in ("7z.exe", "7za.exe"):
        exe_src = os.path.join(ROOT, name)
        if os.path.isfile(exe_src):
            shutil.copy2(exe_src, os.path.join(output_dir, name))
            dll_src = os.path.join(ROOT, "7z.dll")
            if os.path.isfile(dll_src):
                shutil.copy2(dll_src, os.path.join(output_dir, "7z.dll"))
            print(f"🗜  Copied {name}")


def main():
    args = sys.argv[1:]
    onefile = "--onefile" in args
    do_clean = "--clean" in args

    token_arg = ""
    for i, arg in enumerate(args):
        if arg == "--token" and i + 1 < len(args):
            token_arg = args[i + 1]
        elif arg.startswith("--token="):
            token_arg = arg.split("=", 1)[1]

    os_name = get_os()
    mode = "one-file" if onefile else "one-folder"

    print("+==========================================+")
    print(f"|  UR Tools v{VERSION} - Build ({os_name})       |")
    print(f"|  Mode: {mode:<33}|")
    print("+==========================================+")
    print()

    try:
        import PyInstaller

        print(f"✔  PyInstaller {PyInstaller.__version__}")
    except ImportError:
        print("✖  PyInstaller chưa cài. Chạy: pip install pyinstaller")
        sys.exit(1)

    if do_clean:
        clean()

    token_path = prepare_token(token_arg)
    cmd = build_command(onefile, token_path)
    print(f"\n🔨  Lệnh build:\n   {' '.join(cmd)}\n")

    rc = subprocess.call(cmd, cwd=ROOT)
    if rc != 0:
        print(f"\n✖  Build thất bại (mã {rc})")
        sys.exit(rc)

    print("\n✔  Build thành công!")
    if not onefile:
        copy_extras()

    output_dir = os.path.join(DIST_DIR, APP_NAME)
    if onefile:
        ext = ".exe" if os_name == "windows" else ""
        print(f"\n📦  File đầu ra: {os.path.join(DIST_DIR, f'{APP_NAME}{ext}')}")
    else:
        print(f"\n📦  Thư mục đầu ra: {output_dir}")


if __name__ == "__main__":
    main()
