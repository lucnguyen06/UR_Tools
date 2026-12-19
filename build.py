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

import json
import os
import shutil
import subprocess
import sys


# ── Cấu hình ──
APP_NAME = "URTools"
ENTRY = "app.py"
ICON_WIN = "logo.ico"
ICON_MAC = "logo.icns"
VERSION = "2.0.0"

ROOT = os.path.dirname(os.path.abspath(__file__))
DIST_DIR = os.path.join(ROOT, "dist")
BUILD_DIR = os.path.join(ROOT, "build")
WEB_DIST = os.path.join(ROOT, "web", "dist")

HOOKS_DIR = os.path.join(ROOT, "hooks")

TOKEN_NAME = "token.enc"
TOKEN_PLAIN = "token.pickle"

EXE_CONFIG_XML = """<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <runtime>
    <loadFromRemoteSources enabled="true" />
  </runtime>
</configuration>
"""

MACHO_MAGICS = (
    b"\xfe\xed\xfa\xce",
    b"\xfe\xed\xfa\xcf",
    b"\xce\xfa\xed\xfe",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
    b"\xbe\xba\xfe\xca",
)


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


def build_command(onefile=False, token_path="", dist_dir=DIST_DIR):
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
        dist_dir,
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

    if os_name == "macos":
        cmd += ["--osx-bundle-identifier", "com.urtools.app"]
    elif os_name == "linux" and os.path.isdir(HOOKS_DIR):
        cmd += ["--additional-hooks-dir", HOOKS_DIR]

    if os_name == "linux":
        cmd.append("--strip")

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
        "bottle",
        "proxy_tools",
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
    if os_name == "windows":
        cmd += [
            "--collect-all",
            "pythonnet",
            "--collect-all",
            "clr_loader",
        ]
        hidden += [
            "webview.platforms.winforms",
            "webview.platforms.edgechromium",
            "clr",
            "clr_loader",
            "pythonnet",
        ]
    elif os_name == "macos":
        hidden += [
            "webview.platforms.cocoa",
            "objc",
            "AppKit",
            "Foundation",
            "WebKit",
            "Quartz",
            "UniformTypeIdentifiers",
        ]
    elif os_name == "linux":
        hidden += [
            "webview.platforms.gtk",
            "gi",
            "gi.repository.Gtk",
            "gi.repository.Gdk",
            "gi.repository.Gio",
            "gi.repository.GLib",
            "gi.repository.Soup",
            "gi.repository.WebKit2",
        ]
    for h in hidden:
        cmd += ["--hidden-import", h]

    # Keep "unittest": pyparsing.testing (imported by httplib2/googleapiclient) requires it at runtime.
    excludes = [
        "PyQt6",
        "qfluentwidgets",
        "tkinter",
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


def clean(dist_dir=DIST_DIR):
    """Xóa thư mục build/dist cũ (kiểm tra file .exe có đang bị khóa trước)."""
    if get_os() == "windows":
        exe_candidates = (
            os.path.join(dist_dir, APP_NAME, f"{APP_NAME}.exe"),
            os.path.join(dist_dir, f"{APP_NAME}.exe"),
        )
        for exe in exe_candidates:
            if os.path.isfile(exe):
                try:
                    with open(exe, "r+b"):
                        pass
                except PermissionError:
                    print("✖  URTools.exe đang chạy — hãy đóng ứng dụng rồi chạy lại build.py --clean.")
                    sys.exit(1)

    for d in (BUILD_DIR, dist_dir):
        if os.path.exists(d):
            print(f"🗑  Xóa {d}")
            shutil.rmtree(d)
    spec = os.path.join(ROOT, f"{APP_NAME}.spec")
    if os.path.exists(spec):
        os.remove(spec)


def _ensure_unix_pt_executable(pt_dir):
    """Đảm bảo adb/fastboot và các binary trong platform-tools có quyền chạy trên Linux/macOS."""
    if get_os() == "windows" or not os.path.isdir(pt_dir):
        return
    names = (
        "adb",
        "fastboot",
        "mke2fs",
        "make_f2fs",
        "make_f2fs_casefold",
        "e2fsdroid",
        "etc1tool",
        "hprof-conv",
        "sqlite3",
    )
    for name in names:
        path = os.path.join(pt_dir, name)
        if os.path.isfile(path):
            try:
                mode = os.stat(path).st_mode
                os.chmod(path, mode | 0o755)
            except OSError:
                pass


def write_windows_exe_config(output_dir):
    """Ghi URTools.exe.config để .NET Framework nạp được DLL tải từ Internet (Zone.Identifier)."""
    os.makedirs(output_dir, exist_ok=True)
    cfg_path = os.path.join(output_dir, f"{APP_NAME}.exe.config")
    with open(cfg_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(EXE_CONFIG_XML)
    print(f"[config] Wrote {os.path.basename(cfg_path)} -> {output_dir}")
    return cfg_path


def _is_macho_file(path):
    try:
        with open(path, "rb") as f:
            head = f.read(4)
        return head in MACHO_MAGICS
    except OSError:
        return False


def sign_macos_bundle(app_bundle):
    """Ký ad-hoc lại các binary phụ (platform-tools/scrcpy) và toàn bộ .app bundle trên macOS."""
    if get_os() != "macos" or not os.path.isdir(app_bundle):
        return False
    codesign = shutil.which("codesign")
    if not codesign:
        print("[warn] codesign not found — skipping macOS ad-hoc signing.")
        return False

    mac_bin_dir = os.path.join(app_bundle, "Contents", "MacOS")
    for sub in ("platform-tools", "scrcpy"):
        sub_dir = os.path.join(mac_bin_dir, sub)
        if not os.path.isdir(sub_dir):
            continue
        for root, _dirs, files in os.walk(sub_dir):
            for name in sorted(files):
                fpath = os.path.join(root, name)
                if os.path.islink(fpath) or not _is_macho_file(fpath):
                    continue
                rc = subprocess.call([codesign, "--force", "--sign", "-", fpath])
                if rc != 0:
                    print(f"[error] codesign failed for {fpath} (code {rc})")
                    return False

    rc = subprocess.call([codesign, "--force", "--deep", "--sign", "-", app_bundle])
    if rc != 0:
        print(f"[error] codesign failed for {app_bundle} (code {rc})")
        return False
    print(f"[sign] Ad-hoc signed macOS bundle: {app_bundle}")
    return True


def _copy_extras_to(output_dir):
    """Copy config, platform-tools và tiện ích phụ vào một thư mục đích."""
    if get_os() == "windows":
        write_windows_exe_config(output_dir)

    config_src = os.path.join(ROOT, "config.json")
    if os.path.isfile(config_src):
        try:
            with open(config_src, "r", encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            cfg = {}
        if isinstance(cfg, dict):
            portable_cfg = {
                k: v for k, v in cfg.items() if k not in ("platform_tools_path", "gdrive_dest")
            }
            if portable_cfg:
                with open(os.path.join(output_dir, "config.json"), "w", encoding="utf-8") as f:
                    json.dump(portable_cfg, f, indent=4, ensure_ascii=False)
                print(f"📄  Copied portable config.json -> {output_dir}")

    pt_src = os.path.join(ROOT, "platform-tools")
    pt_dst = os.path.join(output_dir, "platform-tools")
    if os.path.isdir(pt_src) and not os.path.isdir(pt_dst):
        shutil.copytree(pt_src, pt_dst)
        _ensure_unix_pt_executable(pt_dst)
        print(f"📁  Copied platform-tools/ -> {output_dir}")

    sc_src = os.path.join(ROOT, "scrcpy")
    sc_dst = os.path.join(output_dir, "scrcpy")
    if os.path.isdir(sc_src) and not os.path.isdir(sc_dst):
        shutil.copytree(sc_src, sc_dst)
        print(f"📁  Copied scrcpy/ -> {output_dir}")

    for name in ("7z.exe", "7za.exe"):
        exe_src = os.path.join(ROOT, name)
        if os.path.isfile(exe_src):
            shutil.copy2(exe_src, os.path.join(output_dir, name))
            dll_src = os.path.join(ROOT, "7z.dll")
            if os.path.isfile(dll_src):
                shutil.copy2(dll_src, os.path.join(output_dir, "7z.dll"))
            print(f"🗜  Copied {name} -> {output_dir}")


def prune_discovery_docs(dist_dir=DIST_DIR, keep=("drive.v3.json",)):
    """Xóa các Google API discovery JSON không dùng, chỉ giữ lại drive.v3.json."""
    if not dist_dir or not os.path.isdir(dist_dir):
        return 0, 0
    keep_set = set(keep)
    suffix = os.path.join("googleapiclient", "discovery_cache", "documents")
    removed = 0
    freed = 0
    for root, _dirs, files in os.walk(dist_dir, followlinks=False):
        norm_root = os.path.normpath(root)
        if not (norm_root == suffix or norm_root.endswith(os.sep + suffix)):
            continue
        for name in files:
            if name.endswith(".json") and name not in keep_set:
                path = os.path.join(root, name)
                try:
                    freed += os.path.getsize(path)
                    os.remove(path)
                    removed += 1
                except OSError:
                    pass
    if removed:
        print(f"[clean] Pruned {removed} unused discovery docs ({freed / (1024 * 1024):.1f} MB)")
    return removed, freed


def prune_linux_icons(dist_dir=DIST_DIR):
    """Xóa bộ icon/cursor desktop Ubuntu dư thừa mà PyInstaller GTK hook kéo vào."""
    if not dist_dir or not os.path.isdir(dist_dir):
        return 0, 0
    suffix = os.path.join("share", "icons")
    drop_themes = (
        "Humanity",
        "Humanity-Dark",
        "ubuntu-mono-light",
        "ubuntu-mono-dark",
        "LoginIcons",
        "HighContrast",
    )
    removed = 0
    freed = 0
    for root, dirs, _files in os.walk(dist_dir, followlinks=False):
        norm_root = os.path.normpath(root)
        if not (norm_root == suffix or norm_root.endswith(os.sep + suffix)):
            continue
        targets = [os.path.join(root, name) for name in drop_themes]
        targets.append(os.path.join(root, "Adwaita", "cursors"))
        for target in targets:
            if not os.path.isdir(target) or os.path.islink(target):
                continue
            for tr_root, _tr_dirs, tr_files in os.walk(target, followlinks=False):
                for fname in tr_files:
                    fpath = os.path.join(tr_root, fname)
                    try:
                        if not os.path.islink(fpath):
                            freed += os.path.getsize(fpath)
                        removed += 1
                    except OSError:
                        pass
            shutil.rmtree(target, ignore_errors=True)
        dirs[:] = [d for d in dirs if d not in drop_themes]
    if removed:
        print(f"[clean] Pruned {removed} unused Linux icon files ({freed / (1024 * 1024):.1f} MB)")
    return removed, freed


def copy_extras(dist_dir=DIST_DIR):
    """Copy các file cần thiết vào thư mục dist (và .app/Contents/MacOS nếu có)."""
    targets = []
    onedir = os.path.join(dist_dir, APP_NAME)
    if os.path.isdir(onedir):
        targets.append(onedir)

    if get_os() == "macos":
        mac_bin_dir = os.path.join(dist_dir, f"{APP_NAME}.app", "Contents", "MacOS")
        if os.path.isdir(mac_bin_dir):
            targets.append(mac_bin_dir)

    if not targets:
        targets.append(dist_dir)

    for target in targets:
        _copy_extras_to(target)


def main():
    args = sys.argv[1:]
    onefile = "--onefile" in args
    do_clean = "--clean" in args

    token_arg = ""
    dist_arg = ""
    for i, arg in enumerate(args):
        if arg == "--token" and i + 1 < len(args):
            token_arg = args[i + 1]
        elif arg.startswith("--token="):
            token_arg = arg.split("=", 1)[1]
        elif arg == "--distpath" and i + 1 < len(args):
            dist_arg = args[i + 1]
        elif arg.startswith("--distpath="):
            dist_arg = arg.split("=", 1)[1]

    dist_dir = (
        os.path.abspath(dist_arg)
        if dist_arg and os.path.isabs(dist_arg)
        else (os.path.join(ROOT, dist_arg) if dist_arg else DIST_DIR)
    )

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
        clean(dist_dir)

    token_path = prepare_token(token_arg)
    cmd = build_command(onefile, token_path, dist_dir)
    print(f"\n🔨  Lệnh build:\n   {' '.join(cmd)}\n")

    rc = subprocess.call(cmd, cwd=ROOT)
    if rc != 0:
        print(f"\n✖  Build thất bại (mã {rc})")
        sys.exit(rc)

    print("\n✔  Build thành công!")
    prune_discovery_docs(dist_dir)
    if os_name == "linux":
        prune_linux_icons(dist_dir)
    mac_bundle = os.path.join(dist_dir, f"{APP_NAME}.app")
    if not onefile or (os_name == "macos" and os.path.isdir(mac_bundle)):
        copy_extras(dist_dir)
    elif os_name == "windows" and onefile:
        write_windows_exe_config(dist_dir)

    if os_name == "macos" and os.path.isdir(mac_bundle):
        if not sign_macos_bundle(mac_bundle):
            sys.exit(1)

    output_dir = os.path.join(dist_dir, APP_NAME)
    if os_name == "macos" and os.path.isdir(mac_bundle):
        print(f"\n📦  App bundle macOS: {mac_bundle}")
    elif onefile:
        ext = ".exe" if os_name == "windows" else ""
        print(f"\n📦  File đầu ra: {os.path.join(dist_dir, f'{APP_NAME}{ext}')}")
    else:
        print(f"\n📦  Thư mục đầu ra: {output_dir}")


if __name__ == "__main__":
    main()
