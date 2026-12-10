"""Persistent per-run flash log storage in <app_dir>/logs/."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import datetime
from typing import Any

_SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9_-]+")
_FILENAME_META_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_(.+?)(?:_(?:OK|FAIL|ABORTED))?\.txt$",
    re.IGNORECASE,
)


def logs_dir(app_dir: str) -> str:
    return os.path.join(app_dir, "logs")


def _safe_slug(text: str) -> str:
    cleaned = _SAFE_SLUG_RE.sub("_", (text or "").strip()).strip("_-")
    return cleaned or "unknown"


def _human_size(size: int) -> str:
    val = float(max(0, int(size)))
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024 or unit == "GB":
            return f"{int(val)} {unit}" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return "0 B"


def _safe_log_path(base_dir: str, filename: str) -> str | None:
    if not isinstance(filename, str) or not filename:
        return None
    if os.path.basename(filename) != filename:
        return None
    if not filename.lower().endswith(".txt"):
        return None
    root = os.path.abspath(base_dir)
    candidate = os.path.abspath(os.path.join(root, filename))
    if os.path.dirname(candidate) != root:
        return None
    return candidate


def _extract_codename(filename: str) -> str:
    m = _FILENAME_META_RE.match(filename)
    return m.group(1) if m else ""


def _parse_status(filename: str, active_filename: str = "") -> str:
    if active_filename and filename == active_filename:
        return "running"
    upper = filename.upper()
    if upper.endswith("_OK.TXT"):
        return "ok"
    if upper.endswith("_FAIL.TXT"):
        return "fail"
    if upper.endswith("_ABORTED.TXT"):
        return "aborted"
    return "info"


class RunLogSession:
    """Thread-safe streaming writer for a single flash execution log."""

    def __init__(
        self,
        base_dir: str,
        codename: str = "",
        device_name: str = "",
        serial: str = "",
        rom_name: str = "",
        brand: str = "",
        options: dict[str, Any] | None = None,
    ) -> None:
        self.base_dir = os.path.abspath(base_dir)
        os.makedirs(self.base_dir, exist_ok=True)

        now = datetime.now()
        stamp = now.strftime("%Y-%m-%d_%H-%M-%S")
        slug = _safe_slug(codename or device_name)
        base_stem = f"{stamp}_{slug}"
        candidate_stem = base_stem
        counter = 2
        while any(
            os.path.exists(os.path.join(self.base_dir, f"{candidate_stem}{sfx}.txt"))
            for sfx in ("", "_OK", "_FAIL", "_ABORTED")
        ):
            candidate_stem = f"{base_stem}_{counter}"
            counter += 1
        filename = f"{candidate_stem}.txt"

        self.filename = filename
        self.path = os.path.join(self.base_dir, filename)
        self.started_monotonic = time.monotonic()
        self._lock = threading.Lock()
        self._closed = False
        self._fh = open(self.path, "w", encoding="utf-8")

        header_lines = [
            "=== UR Tools Flash Log ===",
            f"Started: {now.strftime('%Y-%m-%d %H:%M:%S')}",
            f"Device: {device_name or 'N/A'} | Codename: {codename or 'N/A'} | Serial: {serial or 'N/A'}",
            f"ROM: {rom_name or 'N/A'} | Brand: {brand or 'N/A'}",
            f"Options: {json.dumps(options or {}, ensure_ascii=False)}",
            "=" * 40,
            "",
        ]
        self._fh.write("\n".join(header_lines))
        self._fh.flush()

    def write(self, text: str) -> None:
        line = "" if text is None else str(text)
        with self._lock:
            if self._closed:
                return
            try:
                self._fh.write(line + "\n")
                self._fh.flush()
            except OSError:
                pass

    def finish(self, status: str, message: str = "") -> str:
        with self._lock:
            if self._closed:
                return self.filename
            self._closed = True

            norm = (status or "fail").strip().lower()
            if norm == "ok":
                suffix = "OK"
            elif norm == "aborted":
                suffix = "ABORTED"
            else:
                suffix = "FAIL"

            elapsed = int(max(0.0, time.monotonic() - self.started_monotonic))
            footer_lines = [
                "",
                "=" * 40,
                f"Finished: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                f"Duration: {elapsed}s",
                f"Status: {suffix}",
            ]
            if message:
                footer_lines.append(f"Message: {message}")
            footer_lines.append("")

            try:
                self._fh.write("\n".join(footer_lines))
                self._fh.flush()
            except OSError:
                pass
            finally:
                try:
                    self._fh.close()
                except OSError:
                    pass

            stem = os.path.splitext(self.filename)[0]
            final_name = f"{stem}_{suffix}.txt"
            final_path = os.path.join(self.base_dir, final_name)
            counter = 2
            while os.path.exists(final_path) and final_path != self.path:
                final_name = f"{stem}_{counter}_{suffix}.txt"
                final_path = os.path.join(self.base_dir, final_name)
                counter += 1
            try:
                os.replace(self.path, final_path)
                self.filename = final_name
                self.path = final_path
            except OSError:
                pass
            return self.filename


def list_run_logs(base_dir: str, active_filename: str = "") -> list[dict[str, Any]]:
    if not os.path.isdir(base_dir):
        return []
    entries: list[dict[str, Any]] = []
    try:
        names = os.listdir(base_dir)
    except OSError:
        return []

    for name in names:
        path = _safe_log_path(base_dir, name)
        if not path or not os.path.isfile(path):
            continue
        try:
            st = os.stat(path)
        except OSError:
            continue
        entries.append({
            "filename": name,
            "path": path,
            "size_bytes": st.st_size,
            "size_text": _human_size(st.st_size),
            "modified_ts": st.st_mtime,
            "modified_text": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
            "status": _parse_status(name, active_filename=active_filename),
            "codename": _extract_codename(name),
        })

    entries.sort(key=lambda item: (item["modified_ts"], item["filename"]), reverse=True)
    return entries


def read_run_log(base_dir: str, filename: str) -> tuple[bool, str]:
    path = _safe_log_path(base_dir, filename)
    if not path or not os.path.isfile(path):
        return False, "Log file not found."
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return True, f.read()
    except OSError as exc:
        return False, str(exc)


def delete_run_log(base_dir: str, filename: str) -> tuple[bool, str]:
    path = _safe_log_path(base_dir, filename)
    if not path or not os.path.isfile(path):
        return False, "Log file not found."
    try:
        os.remove(path)
        return True, ""
    except OSError as exc:
        return False, str(exc)


def clear_run_logs(base_dir: str, keep_filename: str = "") -> int:
    if not os.path.isdir(base_dir):
        return 0
    deleted = 0
    try:
        names = os.listdir(base_dir)
    except OSError:
        return 0
    for name in names:
        if keep_filename and name == keep_filename:
            continue
        path = _safe_log_path(base_dir, name)
        if not path or not os.path.isfile(path):
            continue
        try:
            os.remove(path)
            deleted += 1
        except OSError:
            pass
    return deleted
