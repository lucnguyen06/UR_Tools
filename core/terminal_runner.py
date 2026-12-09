"""Pure-Python ADB/Fastboot terminal command runner and dropped-file action builder."""
from __future__ import annotations

import os
import shlex
import subprocess
import threading

from core.adb_fastboot import ADBFastbootManager, IS_WINDOWS, get_startup_info
from core.events import WorkerThread, signal
from core.translator import tr

IMAGE_EXTENSIONS = (".img", ".bin", ".mbn", ".elf")
DEFAULT_PUSH_DEST = "/sdcard/Download/"


def quote_path(path: str) -> str:
    return f'"{path}"'


def human_size(path: str) -> str:
    try:
        size = float(os.path.getsize(path))
    except OSError:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return ""


def split_command(text: str) -> list[str]:
    """Tách lệnh thành tham số, giữ nguyên đường dẫn Windows có dấu cách."""
    text = (text or "").strip()
    if not text:
        return []
    try:
        tokens = shlex.split(text, posix=False)
    except ValueError:
        tokens = text.split()

    cleaned: list[str] = []
    for token in tokens:
        if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
            token = token[1:-1]
        cleaned.append(token)
    return cleaned


def resolve_command(manager: ADBFastbootManager, text: str) -> tuple[list[str] | None, str]:
    """Phân tích lệnh user nhập; trả về (argv, error_msg)."""
    parts = split_command(text)
    if not parts:
        return None, ""

    cmd_name = parts[0].lower()
    args = parts[1:]

    if cmd_name == "adb":
        if manager.adb_path:
            return [manager.adb_path] + args, ""
        return None, tr("ADB is not configured. Go to Settings to set it up.")
    if cmd_name == "fastboot":
        if manager.fastboot_path:
            return [manager.fastboot_path] + args, ""
        return None, tr("Fastboot is not configured. Go to Settings to set it up.")
    return None, tr("Unsupported command: '{0}'. Only 'adb' and 'fastboot' are supported.").format(cmd_name)


def available_drop_actions(ext: str) -> list[dict[str, str]]:
    """Danh sách thao tác cho file được thả vào Terminal theo phần mở rộng."""
    ext = (ext or "").lower()
    actions: list[dict[str, str]] = []
    if ext in IMAGE_EXTENSIONS:
        actions.append({
            "key": "flash",
            "label": tr("Flash to a partition (fastboot flash)"),
            "hint": tr("Device must be in Bootloader/Fastboot mode."),
        })
        if ext == ".img":
            actions.append({
                "key": "boot",
                "label": tr("Boot temporarily, no flashing (fastboot boot)"),
                "hint": tr("Device must be in Bootloader/Fastboot mode."),
            })
    elif ext == ".zip":
        actions.append({
            "key": "sideload",
            "label": tr("Sideload via recovery (adb sideload)"),
            "hint": tr("Device must be in Recovery → Apply update from ADB."),
        })
        actions.append({
            "key": "update",
            "label": tr("Flash full ROM zip (fastboot update)"),
            "hint": tr("Device must be in Bootloader/Fastboot mode."),
        })
    elif ext == ".apk":
        actions.append({
            "key": "install",
            "label": tr("Install app (adb install -r)"),
            "hint": tr("Device must be in System mode with USB debugging on."),
        })

    actions.append({
        "key": "push",
        "label": tr("Push to device storage (adb push)"),
        "hint": tr("Enter the folder on the device to copy the file into."),
    })
    actions.append({
        "key": "insert",
        "label": tr("Only put the path in the command box"),
        "hint": tr("The command is not run; you can edit it before pressing Enter."),
    })
    return actions


def inspect_dropped_file(file_path: str) -> dict[str, object]:
    """Trả về thông tin file và các thao tác khả dụng cho UI DropActionModal."""
    norm = os.path.normpath(file_path)
    name = os.path.basename(norm)
    stem, ext = os.path.splitext(name)
    return {
        "name": name,
        "path": norm,
        "size_text": human_size(norm),
        "ext": ext.lower(),
        "default_partition": stem,
        "default_dest": DEFAULT_PUSH_DEST,
        "actions": available_drop_actions(ext),
    }


def build_drop_command(file_path: str, action: str, partition: str = "", dest: str = "") -> str:
    """Dựng chuỗi lệnh ADB/Fastboot từ file và lựa chọn của người dùng."""
    path = quote_path(os.path.normpath(file_path))
    if action == "flash":
        part = (partition or "").strip()
        return f"fastboot flash {part} {path}"
    if action == "boot":
        return f"fastboot boot {path}"
    if action == "sideload":
        return f"adb sideload {path}"
    if action == "update":
        return f"fastboot update {path}"
    if action == "install":
        return f"adb install -r {path}"
    if action == "push":
        dest_val = (dest or "").strip() or DEFAULT_PUSH_DEST
        dest_arg = quote_path(dest_val) if " " in dest_val else dest_val
        return f"adb push {path} {dest_arg}"
    return path


class CommandRunner(WorkerThread):
    """Thread chạy lệnh ADB/Fastboot và stream output real-time."""

    output_signal = signal(str)
    finished_signal = signal(int)

    def __init__(self, cmd: list[str], cwd: str | None = None) -> None:
        super().__init__()
        self.cmd = cmd
        self.cwd = cwd
        self._proc: subprocess.Popen[str] | None = None
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        proc = self._proc
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=2)
            return
        except Exception:
            pass
        if IS_WINDOWS:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    startupinfo=get_startup_info(),
                    timeout=5,
                )
            except Exception:
                pass
        try:
            proc.kill()
        except Exception:
            pass

    def run(self) -> None:
        try:
            self._proc = subprocess.Popen(
                self.cmd,
                cwd=self.cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="ignore",
                startupinfo=get_startup_info(),
                bufsize=1,
            )

            def read_stream(stream) -> None:
                try:
                    for line in iter(stream.readline, ""):
                        if self._cancelled:
                            break
                        stripped = line.rstrip()
                        if stripped:
                            self.output_signal.emit(stripped)
                except Exception:
                    pass

            stdout_t = threading.Thread(target=read_stream, args=(self._proc.stdout,), daemon=True)
            stderr_t = threading.Thread(target=read_stream, args=(self._proc.stderr,), daemon=True)
            stdout_t.start()
            stderr_t.start()

            self._proc.wait()
            stdout_t.join(timeout=5)
            stderr_t.join(timeout=5)

            self.finished_signal.emit(self._proc.returncode if self._proc.returncode is not None else -1)
        except Exception as exc:
            self.output_signal.emit("✖ " + tr("Error: {0}").format(exc))
            self.finished_signal.emit(-1)
