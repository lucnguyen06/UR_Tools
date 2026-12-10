#!/usr/bin/env python3
"""Upload CI release archives to a Telegram chat/channel via Bot API."""
from __future__ import annotations

import argparse
import html
import math
import os
import re
import sys
import tempfile
import time
from typing import Any, Sequence

import requests

MAX_DIRECT_BYTES = 49 * 1024 * 1024
SPLIT_PART_BYTES = 48 * 1024 * 1024
REQUEST_TIMEOUT = (15, 300)
_READ_CHUNK = 1024 * 1024
_DOUBLE_DASH_ID_RE = re.compile(r"^-{2,}(\d+)$")


def normalize_chat_id(raw: str) -> str:
    """Normalize chat IDs, collapsing accidental leading '--' before numeric IDs."""
    text = (raw or "").strip()
    m = _DOUBLE_DASH_ID_RE.match(text)
    if m:
        return f"-{m.group(1)}"
    return text


def redact_token(text: str, token: str) -> str:
    """Scrub the Telegram bot token from error messages and logs."""
    if not token:
        return text
    return text.replace(token, "<REDACTED>")


def human_size(size: int) -> str:
    """Format a byte size into a compact human-readable string."""
    val = float(max(0, size))
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{int(val)} B" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{val:.1f} GB"


def split_file_parts(
    path: str,
    out_dir: str,
    chunk_bytes: int = SPLIT_PART_BYTES,
) -> list[str]:
    """Stream-split a large archive into <basename>.001, .002, ... files."""
    if chunk_bytes <= 0:
        raise ValueError("chunk_bytes must be positive")
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.basename(path)
    parts: list[str] = []
    idx = 0

    with open(path, "rb") as src:
        while True:
            chunk_head = src.read(min(_READ_CHUNK, chunk_bytes))
            if not chunk_head:
                break
            idx += 1
            part_path = os.path.join(out_dir, f"{base}.{idx:03d}")
            written = 0
            with open(part_path, "wb") as dst:
                dst.write(chunk_head)
                written += len(chunk_head)
                while written < chunk_bytes:
                    buf = src.read(min(_READ_CHUNK, chunk_bytes - written))
                    if not buf:
                        break
                    dst.write(buf)
                    written += len(buf)
            parts.append(part_path)

    if not parts:
        empty_part = os.path.join(out_dir, f"{base}.001")
        with open(empty_part, "wb"):
            pass
        parts.append(empty_part)

    return sorted(parts)


def telegram_request(
    session: Any,
    token: str,
    method: str,
    *,
    data: dict[str, Any] | None = None,
    files: dict[str, Any] | None = None,
    retries: int = 3,
) -> dict[str, Any]:
    """Call a Telegram Bot API method with retries and token redaction."""
    url = f"https://api.telegram.org/bot{token}/{method}"
    last_err = ""

    for attempt in range(1, max(1, retries) + 1):
        if files:
            for file_spec in files.values():
                stream = file_spec[1] if isinstance(file_spec, tuple) and len(file_spec) > 1 else file_spec
                if hasattr(stream, "seek"):
                    stream.seek(0)
        try:
            resp = session.post(url, data=data, files=files, timeout=REQUEST_TIMEOUT)
        except requests.RequestException as exc:
            last_err = redact_token(str(exc), token)
            if attempt < retries:
                time.sleep(min(2 * attempt, 10))
                continue
            raise RuntimeError(f"Telegram {method} request failed: {last_err}") from exc

        try:
            payload = resp.json()
        except ValueError:
            payload = {"ok": False, "description": resp.text[:300]}

        if resp.status_code == 429 and attempt < retries:
            retry_after = (payload.get("parameters") or {}).get("retry_after", 5)
            time.sleep(max(1, min(int(retry_after), 60)))
            continue
        if resp.status_code >= 500 and attempt < retries:
            last_err = redact_token(str(payload.get("description") or f"HTTP {resp.status_code}"), token)
            time.sleep(min(2 * attempt, 10))
            continue

        if resp.ok and payload.get("ok"):
            return payload

        desc = payload.get("description") or f"HTTP {resp.status_code}"
        raise RuntimeError(f"Telegram {method} error: {redact_token(str(desc), token)}")

    raise RuntimeError(f"Telegram {method} failed: {redact_token(last_err, token)}")


def _build_summary_html(
    files: Sequence[str],
    *,
    ref: str = "",
    sha: str = "",
    run_url: str = "",
    release_url: str = "",
    max_direct_bytes: int = MAX_DIRECT_BYTES,
    split_part_bytes: int = SPLIT_PART_BYTES,
) -> str:
    lines = ["<b>🚀 UR Tools Build Artifacts</b>"]
    meta_parts: list[str] = []
    if ref:
        meta_parts.append(f"Ref: <code>{html.escape(ref)}</code>")
    if sha:
        meta_parts.append(f"Commit: <code>{html.escape(sha[:7])}</code>")
    if meta_parts:
        lines.append(" | ".join(meta_parts))

    lines.append("")
    for path in files:
        name = html.escape(os.path.basename(path))
        size = os.path.getsize(path)
        size_str = human_size(size)
        if size > max_direct_bytes:
            n_parts = max(1, math.ceil(size / split_part_bytes))
            lines.append(f"• <code>{name}</code> — {size_str} (split into {n_parts} parts)")
        else:
            lines.append(f"• <code>{name}</code> — {size_str}")

    links: list[str] = []
    if run_url:
        links.append(f'<a href="{html.escape(run_url, quote=True)}">GitHub Actions Run</a>')
    if release_url:
        links.append(f'<a href="{html.escape(release_url, quote=True)}">GitHub Release</a>')
    if links:
        lines.append("")
        lines.append(" | ".join(links))

    return "\n".join(lines)


def upload_artifacts(
    token: str,
    chat_id: str,
    files: Sequence[str],
    *,
    thread_id: str = "",
    ref: str = "",
    sha: str = "",
    run_url: str = "",
    release_url: str = "",
    max_direct_bytes: int = MAX_DIRECT_BYTES,
    split_part_bytes: int = SPLIT_PART_BYTES,
    session: Any = None,
) -> list[str]:
    """Send a build summary message and upload each archive (splitting if needed)."""
    clean_token = (token or "").strip()
    clean_chat = normalize_chat_id(chat_id)
    if not clean_token:
        raise ValueError("Missing Telegram bot token.")
    if not clean_chat:
        raise ValueError("Missing Telegram chat ID.")

    sorted_files = sorted(
        (os.path.abspath(p) for p in files if os.path.isfile(p)),
        key=lambda p: os.path.basename(p).lower(),
    )
    if not sorted_files:
        raise FileNotFoundError("No build archive files found to upload.")

    base_data: dict[str, Any] = {"chat_id": clean_chat}
    clean_thread = (thread_id or "").strip()
    if clean_thread:
        base_data["message_thread_id"] = clean_thread

    own_session = session is None
    sess = session or requests.Session()
    uploaded: list[str] = []

    try:
        summary_html = _build_summary_html(
            sorted_files,
            ref=ref,
            sha=sha,
            run_url=run_url,
            release_url=release_url,
            max_direct_bytes=max_direct_bytes,
            split_part_bytes=split_part_bytes,
        )
        telegram_request(
            sess,
            clean_token,
            "sendMessage",
            data={
                **base_data,
                "text": summary_html,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
        )

        for path in sorted_files:
            name = os.path.basename(path)
            size = os.path.getsize(path)
            if size <= max_direct_bytes:
                with open(path, "rb") as fh:
                    telegram_request(
                        sess,
                        clean_token,
                        "sendDocument",
                        data={**base_data, "caption": f"📦 {name} ({human_size(size)})"},
                        files={"document": (name, fh)},
                    )
                uploaded.append(name)
                print(f"[OK] Uploaded {name} ({human_size(size)})")
            else:
                with tempfile.TemporaryDirectory() as tmp_dir:
                    parts = split_file_parts(path, tmp_dir, split_part_bytes)
                    total = len(parts)
                    for idx, part_path in enumerate(parts, start=1):
                        part_name = os.path.basename(part_path)
                        part_size = os.path.getsize(part_path)
                        caption = f"📦 {part_name} (Part {idx}/{total} — {human_size(part_size)})"
                        with open(part_path, "rb") as fh:
                            telegram_request(
                                sess,
                                clean_token,
                                "sendDocument",
                                data={**base_data, "caption": caption},
                                files={"document": (part_name, fh)},
                            )
                        uploaded.append(part_name)
                        print(f"[OK] Uploaded {part_name} (Part {idx}/{total}, {human_size(part_size)})")
    finally:
        if own_session and hasattr(sess, "close"):
            sess.close()

    return uploaded


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Upload build artifacts to Telegram.")
    parser.add_argument("--dir", dest="directory", default="", help="Directory of archives to upload.")
    parser.add_argument("--files", nargs="*", default=[], help="Explicit archive file paths.")
    parser.add_argument("--ref", default="", help="Git ref or tag name.")
    parser.add_argument("--sha", default="", help="Git commit SHA.")
    parser.add_argument("--run-url", default="", help="GitHub Actions run URL.")
    parser.add_argument("--release-url", default="", help="GitHub Release URL.")
    parser.add_argument(
        "--skip-if-unconfigured",
        action="store_true",
        help="Exit 0 when TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is unset.",
    )
    args = parser.parse_args(argv)

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = normalize_chat_id(os.environ.get("TELEGRAM_CHAT_ID", ""))
    thread_id = os.environ.get("TELEGRAM_THREAD_ID", "").strip()

    if args.skip_if_unconfigured and (not token or not chat_id):
        print("Telegram secrets not configured — skipping upload.")
        return 0

    candidates = list(args.files)
    if args.directory and os.path.isdir(args.directory):
        for entry in sorted(os.listdir(args.directory)):
            full = os.path.join(args.directory, entry)
            if os.path.isfile(full):
                candidates.append(full)

    try:
        upload_artifacts(
            token,
            chat_id,
            candidates,
            thread_id=thread_id,
            ref=args.ref,
            sha=args.sha,
            run_url=args.run_url,
            release_url=args.release_url,
        )
    except Exception as exc:
        print(f"[ERROR] {redact_token(str(exc), token)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
