"""Unit tests for pure-Python core/ refactoring, ROM planning, terminal runner, and PyWebView bridge."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
from unittest.mock import patch

import build
from bridge.api import AppApi, RebootWaiter
from scripts.upload_telegram import normalize_chat_id, redact_token, upload_artifacts
from core.adb_fastboot import ADBFastbootManager
from core.device_monitor import DeviceMonitor
from core.flash_worker import FlashWorker
from core.log_store import (
    RunLogSession,
    clear_run_logs,
    delete_run_log,
    list_run_logs,
    logs_dir,
    read_run_log,
)
from core.events import Signal, WorkerThread, signal
from core.gdrive import (
    API_FOLDER_MIME,
    GDriveClient,
    _parse_token_blob,
    extract_os_version,
    split_query_and_os_filters,
)
from core.rom_planner import (
    FlashOptions,
    build_flash_plan,
    check_mode_requirement,
    codename_matches,
    detect_lk_partitions,
    filter_flash_images,
    load_rom_folder,
    parse_rom_config,
)
from core.terminal_runner import (
    build_drop_command,
    inspect_dropped_file,
    resolve_command,
    split_command,
)
from core.tokenstore import (
    MAGIC as TOKEN_MAGIC,
    TokenError,
    build_auth_url,
    build_pkce_pair,
    load_bytes as load_token_bytes,
    load_oauth_client,
    login_and_save,
)
from core.translator import get_language, set_language, tr


class DummyWorker(WorkerThread):
    tick = signal(int)

    def __init__(self) -> None:
        super().__init__()
        self.done = False

    def run(self) -> None:
        self.tick.emit(42)
        time.sleep(0.02)
        self.done = True


class EventsTests(unittest.TestCase):
    def test_signal_isolation_and_disconnect(self) -> None:
        sig = Signal()
        seen: list[int] = []

        def bad_cb(_val: int) -> None:
            raise RuntimeError("boom")

        def good_cb(val: int) -> None:
            seen.append(val)

        sig.connect(bad_cb)
        sig.connect(good_cb)
        sig.emit(7)
        self.assertEqual(seen, [7])

        sig.disconnect(good_cb)
        sig.emit(9)
        self.assertEqual(seen, [7])

    def test_worker_thread_lifecycle(self) -> None:
        w = DummyWorker()
        ticks: list[int] = []
        finished_calls: list[bool] = []
        w.tick.connect(ticks.append)
        w.finished.connect(lambda: finished_calls.append(True))
        w.start()
        self.assertTrue(w.wait(2000))
        self.assertTrue(w.done)
        self.assertEqual(ticks, [42])
        self.assertEqual(finished_calls, [True])
        self.assertFalse(w.isRunning())

    def test_worker_thread_wait_concurrent_with_start(self) -> None:
        class _QuickWorker(WorkerThread):
            def run(self) -> None:
                pass

        errors: list[Exception] = []
        for _ in range(100):
            w = _QuickWorker()
            stop = threading.Event()

            def waiter() -> None:
                while not stop.is_set():
                    try:
                        w.wait(1000)
                    except Exception as exc:
                        errors.append(exc)
                        return

            t = threading.Thread(target=waiter)
            t.start()
            w.start()
            stop.set()
            t.join(timeout=2.0)
            self.assertTrue(w.wait(1000))
            if errors:
                break
        self.assertEqual(errors, [])


class RomPlannerTests(unittest.TestCase):
    def _make_sample_rom(self, root: str, brand: str = "xiaomi") -> str:
        fw = os.path.join(root, "firmware-update")
        imgs = os.path.join(root, "images")
        sys_dir = os.path.join(root, "system")
        os.makedirs(fw, exist_ok=True)
        os.makedirs(imgs, exist_ok=True)
        os.makedirs(sys_dir, exist_ok=True)

        for folder, names in (
            (fw, ["boot.img", "lk.img", "preloader_raw.img", "vbmeta.img", "modem.img"]),
            (imgs, ["boot.img", "vendorboot_stk.img", "vendorboot_edt.img"]),
            (sys_dir, ["super.img", "cust.img"]),
        ):
            for name in names:
                with open(os.path.join(folder, name), "wb") as f:
                    f.write(b"\x00" * 64)

        install_path = os.path.join(root, "flash.install")
        payload = {
            "Brand": brand,
            "Codename": "myron",
            "Codename2": ["myroneea", "myronglobal"],
            "ROM": {"Type": "HyperOS" if brand == "xiaomi" else "ColorOS", "Version": "2.0"},
            "Directory": {
                "Firmware": "firmware-update",
                "Images": "images",
                "System": "system",
            },
        }
        with open(install_path, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        return install_path

    def test_codename_prefix_matching(self) -> None:
        self.assertTrue(codename_matches("myron", "myroneea"))
        self.assertTrue(codename_matches("MYRON", "myron"))
        self.assertFalse(codename_matches("foo", "foobar"))
        self.assertFalse(codename_matches("venus", "star"))
        self.assertTrue(codename_matches("", "myron"))

    def test_parse_xiaomi_scan_priority_and_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_sample_rom(tmp, brand="xiaomi")
            pkg = parse_rom_config(cfg)
            self.assertEqual(pkg.error, "")
            self.assertEqual(pkg.brand, "xiaomi")
            self.assertEqual(pkg.codenames, ["myron", "myroneea", "myronglobal"])

            # boot.img exists in both firmware-update and images; firmware must win
            boot_entries = [i for i in pkg.images if i["partition"].lower() == "boot"]
            self.assertEqual(len(boot_entries), 1)
            self.assertEqual(boot_entries[0]["folder_type"], "firmware")

            opts = FlashOptions(
                wipe_data=True,
                erase_frp=True,
                skip_firmware=False,
                skip_lk=False,
                skip_preloader=True,
                auto_reboot=True,
            )
            self.assertEqual(detect_lk_partitions(pkg.images, opts), ["lk"])

            # Without LK approval, lk is skipped; FRP follows super; ends with -w, set_active a, cdms, reboot
            steps, skipped = build_flash_plan(pkg, opts, approved_lk=set())
            self.assertTrue(any("preloader_raw" in line for line in skipped))
            self.assertTrue(any("lk" in line.lower() for line in skipped))

            args_list = [s["args"] for s in steps]
            self.assertEqual(args_list[0], ["set_active", "a"])
            self.assertIn(["erase", "frp"], args_list)
            super_idx = next(i for i, a in enumerate(args_list) if a[:2] == ["flash", "super"])
            frp_idx = args_list.index(["erase", "frp"])
            self.assertEqual(frp_idx, super_idx + 1)
            self.assertEqual(args_list[-4:], [["-w"], ["set_active", "a"], ["oem", "cdms"], ["reboot"]])
            self.assertTrue(steps[-2].get("ignore_failure"))

    def test_oplus_mode_and_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = self._make_sample_rom(tmp, brand="oplus")
            pkg = parse_rom_config(cfg)
            self.assertEqual(pkg.brand, "oplus")

            opts_no_fix = FlashOptions(skip_lk=True, erase_frp=False)
            self.assertEqual(check_mode_requirement("oplus", False, opts_no_fix), "fastbootd")
            self.assertIsNone(check_mode_requirement("oplus", True, opts_no_fix))

            opts_fix = FlashOptions(
                wipe_data=True,
                erase_frp=True,
                skip_lk=True,
                fix_fake_lock=True,
                fix_fastbootd=True,
            )
            self.assertEqual(check_mode_requirement("oplus", True, opts_fix), "bootloader")

            steps, _ = build_flash_plan(pkg, opts_fix, approved_lk=set())
            types = [s["type"] for s in steps]
            self.assertIn("DELETE_COW", types)
            self.assertIn("SLEEP", types)
            args_list = [s["args"] for s in steps]
            self.assertIn(["reboot", "fastboot"], args_list)
            self.assertIn(["reboot", "bootloader"], args_list)
            self.assertIn(["flash", "modem_a", os.path.join(tmp, "firmware-update", "modem.img")], args_list)

    def test_load_rom_folder_and_skip_firmware(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fw = os.path.join(tmp, "firmware")
            os.makedirs(fw)
            with open(os.path.join(fw, "boot.img"), "wb") as f:
                f.write(b"1234")
            pkg = load_rom_folder(tmp)
            self.assertTrue(pkg.is_folder)
            selected, skipped = filter_flash_images(pkg.images, FlashOptions(skip_firmware=True))
            self.assertEqual(len(selected), 0)
            self.assertEqual(len(skipped), 1)

    def test_skip_modem_partitions_xiaomi_and_oplus(self) -> None:
        self.assertFalse(FlashOptions.from_dict({}).skip_modem)
        self.assertTrue(FlashOptions.from_dict({"skip_modem": True}).skip_modem)

        with tempfile.TemporaryDirectory() as tmp:
            fw = os.path.join(tmp, "firmware-update")
            os.makedirs(fw, exist_ok=True)
            for name in ("boot.img", "modem.img", "modemfirmware.img", "super.img"):
                with open(os.path.join(fw, name), "wb") as fh:
                    fh.write(b"\x00" * 64)

            pkg = load_rom_folder(tmp)
            by_part = {img["partition"].lower(): img for img in pkg.images}
            self.assertTrue(by_part["modem"]["is_modem"])
            self.assertTrue(by_part["modemfirmware"]["is_modem"])
            self.assertFalse(by_part["boot"]["is_modem"])
            self.assertFalse(by_part["super"]["is_modem"])

            # Xiaomi: skip_modem=False includes modem and modemfirmware
            pkg.brand = "xiaomi"
            steps_default, skipped_default = build_flash_plan(pkg, FlashOptions(skip_modem=False))
            args_default = [s["args"] for s in steps_default]
            self.assertEqual(skipped_default, [])
            self.assertIn(["flash", "modem_a", os.path.join(fw, "modem.img")], args_default)
            self.assertIn(["flash", "modem_b", os.path.join(fw, "modem.img")], args_default)
            self.assertIn(["flash", "modemfirmware_a", os.path.join(fw, "modemfirmware.img")], args_default)
            self.assertIn(["flash", "modemfirmware_b", os.path.join(fw, "modemfirmware.img")], args_default)

            # Xiaomi: skip_modem=True skips modem & modemfirmware with Modem log (not LK)
            opts_skip = FlashOptions(skip_modem=True)
            selected, skipped = filter_flash_images(pkg.images, opts_skip)
            self.assertEqual([i["partition"] for i in selected], ["boot", "super"])
            self.assertEqual(sorted(i["partition"] for i in skipped), ["modem", "modemfirmware"])

            steps_skip, skipped_logs = build_flash_plan(pkg, opts_skip)
            args_skip = [s["args"] for s in steps_skip]
            self.assertFalse(
                any(len(a) >= 2 and ("modem" in a[1].lower()) for a in args_skip if a[0] == "flash")
            )
            self.assertIn(tr("Skipped Modem partition: {0}").format("modem"), skipped_logs)
            self.assertIn(tr("Skipped Modem partition: {0}").format("modemfirmware"), skipped_logs)
            self.assertNotIn(tr("Skipped LK partition: {0}").format("modem"), skipped_logs)
            self.assertNotIn(tr("Skipped LK partition: {0}").format("modemfirmware"), skipped_logs)

            # OPLUS: skip_modem=True skips both fw_sys_images modemfirmware and explicit modem_a/b
            pkg.brand = "oplus"
            oplus_steps, _ = build_flash_plan(pkg, opts_skip)
            oplus_args = [s["args"] for s in oplus_steps]
            self.assertFalse(
                any(
                    any("modem" in str(tok).lower() for tok in a)
                    for a in oplus_args
                    if "--slot=all" in a or (len(a) >= 1 and a[0] == "flash")
                )
            )
            self.assertIn(["--slot=all", "flash", "boot", os.path.join(fw, "boot.img")], oplus_args)


class TerminalRunnerTests(unittest.TestCase):
    def test_split_command_preserves_windows_paths(self) -> None:
        tokens = split_command('fastboot flash boot "C:\\My ROMs\\boot image.img"')
        self.assertEqual(tokens, ["fastboot", "flash", "boot", "C:\\My ROMs\\boot image.img"])

    def test_resolve_command_rejects_unknown(self) -> None:
        mgr = ADBFastbootManager()
        argv, err = resolve_command(mgr, "rm -rf /")
        self.assertIsNone(argv)
        self.assertIn("rm", err)

    def test_drop_inspection_and_build(self) -> None:
        with tempfile.NamedTemporaryFile(suffix=".img", delete=False) as tf:
            tf.write(b"\x00" * 1024)
            path = tf.name
        try:
            info = inspect_dropped_file(path)
            keys = [a["key"] for a in info["actions"]]
            self.assertEqual(keys, ["flash", "boot", "push", "insert"])
            cmd = build_drop_command(path, "flash", partition="boot")
            self.assertTrue(cmd.startswith("fastboot flash boot "))
            push_cmd = build_drop_command(path, "push", dest="/sdcard/My Folder/")
            self.assertIn('"/sdcard/My Folder/"', push_cmd)
        finally:
            os.remove(path)


class _FakeEvent:
    def __init__(self) -> None:
        self._items: list[object] = []

    def __iadd__(self, fn: object) -> _FakeEvent:
        self._items.append(fn)
        return self


class _FakeEvents:
    def __init__(self) -> None:
        self.loaded = _FakeEvent()
        self.closing = _FakeEvent()
        self.closed = _FakeEvent()


class _FakeWindow:
    def __init__(self) -> None:
        self.events = _FakeEvents()
        self.js_calls: list[tuple[int, str]] = []
        self.js_event = threading.Event()
        self.destroy_calls = 0

    def run_js(self, script: str) -> None:
        self.js_calls.append((threading.get_ident(), script))
        self.js_event.set()

    def evaluate_js(self, script: str) -> None:
        self.js_calls.append((threading.get_ident(), script))
        self.js_event.set()

    def destroy(self) -> None:
        self.destroy_calls += 1


class _BlockingWorker(WorkerThread):
    def __init__(self) -> None:
        super().__init__()
        self.release = threading.Event()

    def cancel(self) -> None:
        pass

    def run(self) -> None:
        self.release.wait(timeout=5.0)


class _DummyManager:
    def detect_paths(self) -> None:
        pass

    def is_available(self) -> bool:
        return False

    def get_version(self) -> tuple[str, str]:
        return ("N/A", "N/A")

    def get_devices(self) -> list[dict[str, str]]:
        return []


class BridgeSmokeTests(unittest.TestCase):
    def test_bridge_state_and_language_sync(self) -> None:
        prev_lang = get_language()
        api = AppApi()
        dummy_mgr = _DummyManager()
        api.manager = dummy_mgr  # type: ignore[assignment]
        api.monitor.manager = dummy_mgr  # type: ignore[assignment]
        try:
            state = api.get_initial_state()
            self.assertIn("translations", state)
            self.assertIn("tools", state)
            res = api.set_language("en")
            self.assertTrue(res["ok"])
            self.assertEqual(get_language(), "en")
        finally:
            set_language(prev_lang, persist=False)
            api.cleanup()

    def test_device_monitor_interruptible_stop_and_restart(self) -> None:
        mon = DeviceMonitor(_DummyManager())  # type: ignore[arg-type]
        self.assertFalse(mon.isRunning())
        mon.start()
        self.assertTrue(mon.isRunning())
        time.sleep(0.05)

        t0 = time.monotonic()
        mon.stop()
        stopped = mon.wait(500)
        elapsed = time.monotonic() - t0
        self.assertTrue(stopped)
        self.assertLess(elapsed, 0.25)
        self.assertFalse(mon.isRunning())

        mon.start()
        self.assertTrue(mon.isRunning())
        time.sleep(0.05)
        mon.stop()
        self.assertTrue(mon.wait(500))
        self.assertFalse(mon.isRunning())

    def test_reboot_waiter_interruptible_cancel(self) -> None:
        waiter = RebootWaiter(_DummyManager(), serial="SER123", timeout=30)  # type: ignore[arg-type]
        waiter.start()
        time.sleep(0.05)

        t0 = time.monotonic()
        waiter.cancel()
        done = waiter.wait(500)
        elapsed = time.monotonic() - t0
        self.assertTrue(done)
        self.assertLess(elapsed, 0.25)

    def test_on_window_closing_idle_nonblocking_and_no_js(self) -> None:
        api = AppApi()
        win = _FakeWindow()
        worker = _BlockingWorker()
        try:
            api.attach_window(win)  # type: ignore[arg-type]
            api._loaded = True
            api.monitor.manager = _DummyManager()  # type: ignore[assignment]
            api.monitor.start()
            win.js_event.wait(timeout=0.5)
            win.js_calls.clear()
            api._terminal_runner = worker  # type: ignore[assignment]
            worker.start()

            t0 = time.monotonic()
            allow = api._on_window_closing()
            elapsed = time.monotonic() - t0

            self.assertTrue(allow)
            self.assertLess(elapsed, 0.1)
            self.assertTrue(api._closing)
            self.assertFalse(api._loaded)
            self.assertEqual(win.js_calls, [])
            api.cleanup()
            self.assertEqual(win.js_calls, [])
        finally:
            worker.release.set()
            worker.wait(1000)
            api.cleanup()

    def test_on_window_closing_while_flashing_emits_async(self) -> None:
        api = AppApi()
        win = _FakeWindow()
        try:
            api.attach_window(win)  # type: ignore[arg-type]
            api._loaded = True
            api.is_flashing = lambda: True  # type: ignore[method-assign]

            caller_tid = threading.get_ident()
            allow = api._on_window_closing()

            self.assertFalse(allow)
            self.assertTrue(win.js_event.wait(timeout=1.0))
            self.assertEqual(len(win.js_calls), 1)
            emit_tid, script = win.js_calls[0]
            self.assertNotEqual(emit_tid, caller_tid)
            self.assertIn("app:confirm_close", script)
        finally:
            api.cleanup()

    def test_force_close_and_idempotent_cleanup(self) -> None:
        api = AppApi()
        win = _FakeWindow()
        edl_temp = os.path.join(tempfile.gettempdir(), "ntflashtool_edl")
        os.makedirs(edl_temp, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp_app:
            usb_dir = os.path.join(tmp_app, "usb_driver")
            os.makedirs(usb_dir, exist_ok=True)
            api._app_dir = tmp_app
            api.attach_window(win)  # type: ignore[arg-type]
            api._loaded = True
            api.is_flashing = lambda: True  # type: ignore[method-assign]

            cancel_calls = 0
            orig_cancel = api._cancel_romlib_workers

            def counted_cancel(emit: bool = True) -> None:
                nonlocal cancel_calls
                cancel_calls += 1
                orig_cancel(emit=emit)

            api._cancel_romlib_workers = counted_cancel  # type: ignore[method-assign]

            res = api.force_close_app()
            self.assertEqual(res, {"ok": True})
            self.assertTrue(api._force_closing)
            self.assertTrue(api._closing)
            self.assertEqual(win.destroy_calls, 1)
            self.assertEqual(win.js_calls, [])
            self.assertTrue(api._on_window_closing())

            api.cleanup()
            api.cleanup()
            self.assertTrue(api._cleaned_up)
            self.assertEqual(cancel_calls, 1)
            self.assertEqual(win.js_calls, [])
            self.assertFalse(os.path.exists(edl_temp))
            self.assertFalse(os.path.exists(usb_dir))

    def test_sync_ui_ready_and_initial_state_snapshot(self) -> None:
        api = AppApi()
        win = _FakeWindow()
        sample_dev = [{"serial": "FASTBOOT01", "state": "fastboot", "mode": "FASTBOOT"}]
        sample_info = {
            "serial": "FASTBOOT01",
            "mode": "FASTBOOT",
            "name": "thyme",
            "codename": "thyme",
            "bootloader": "Unlocked ✔",
            "slot": "Slot A (A/B)",
        }

        class _FastbootStub:
            def is_available(self) -> bool:
                return True

            def detect_paths(self) -> None:
                pass

            def get_version(self) -> tuple[str, str]:
                return ("1.0.41", "37.0.3")

            def get_devices(self) -> list[dict[str, str]]:
                return sample_dev

            def get_device_info(self, serial: str, mode: str) -> dict[str, str]:
                return sample_info

        try:
            api.attach_window(win)  # type: ignore[arg-type]
            api.manager = _FastbootStub()  # type: ignore[assignment]
            api.monitor.manager = _FastbootStub()  # type: ignore[assignment]

            # Simulate DeviceMonitor emitting during _tools_status() before get_initial_state returns
            orig_tools = api._tools_status

            def tools_with_concurrent_poll() -> dict[str, object]:
                res = orig_tools()
                api._on_devices(sample_dev)
                return res

            api._tools_status = tools_with_concurrent_poll  # type: ignore[method-assign]
            state = api.get_initial_state()
            self.assertEqual(state["devices"], sample_dev)
            self.assertEqual(state["active_serial"], "FASTBOOT01")

            # Wait for DeviceInfoWorker to finish populating _device_info
            if api._info_worker is not None:
                api._info_worker.wait(1000)

            snap = api.sync_ui_ready()
            self.assertEqual(snap["devices"], sample_dev)
            self.assertEqual(snap["active_serial"], "FASTBOOT01")
            self.assertEqual(snap["device_info"], sample_info)
        finally:
            api.cleanup()

    def test_open_cmd_launches_in_platform_tools_dir(self) -> None:
        api = AppApi()
        try:
            with tempfile.TemporaryDirectory() as tmp_app:
                pt_dir = os.path.join(tmp_app, "platform-tools")
                os.makedirs(pt_dir, exist_ok=True)
                adb_exe = os.path.join(pt_dir, "adb.exe" if sys.platform == "win32" else "adb")
                fb_exe = os.path.join(pt_dir, "fastboot.exe" if sys.platform == "win32" else "fastboot")
                for p in (adb_exe, fb_exe):
                    with open(p, "wb") as f:
                        f.write(b"")

                api._app_dir = tmp_app
                api.manager.detect_paths = lambda: None  # type: ignore[method-assign]
                api.manager.adb_path = adb_exe
                api.manager.fastboot_path = fb_exe

                with (
                    patch("bridge.api.subprocess.Popen") as popen_mock,
                    patch("bridge.api.shutil.which", return_value="/usr/bin/xterm"),
                ):
                    res = api.open_cmd()
                    self.assertEqual(res, {"ok": True, "cwd": pt_dir})
                    self.assertEqual(popen_mock.call_count, 1)
                    args, kwargs = popen_mock.call_args
                    if sys.platform == "win32":
                        self.assertEqual(args[0], ["cmd.exe", "/K"])
                        self.assertEqual(kwargs["cwd"], pt_dir)
                        self.assertEqual(kwargs["creationflags"], subprocess.CREATE_NEW_CONSOLE)
                        self.assertTrue(kwargs["close_fds"])
                        first_path = kwargs["env"]["PATH"].split(os.pathsep)[0]
                        self.assertEqual(os.path.normcase(first_path), os.path.normcase(pt_dir))

                    empty_app = os.path.join(tmp_app, "no_tools")
                    os.makedirs(empty_app, exist_ok=True)
                    api._app_dir = empty_app
                    api.manager.adb_path = None
                    api.manager.fastboot_path = None
                    res2 = api.open_cmd()
                    self.assertEqual(res2, {"ok": True, "cwd": empty_app})
                    if sys.platform == "win32":
                        self.assertEqual(popen_mock.call_args.kwargs["cwd"], empty_app)
        finally:
            api.cleanup()

    def test_bridge_per_run_logging_and_cleanup_abort(self) -> None:
        api = AppApi()
        try:
            with tempfile.TemporaryDirectory() as tmp_app:
                api._app_dir = tmp_app
                api._logs_dir = logs_dir(tmp_app)
                api._device_info = {"serial": "ABC123", "codename": "thyme", "name": "Xiaomi 10S"}

                api._begin_run_log(serial="ABC123", options_dict={"wipe_data": True})
                api._queue_log("flash", "line 1")
                api._queue_log("flash", "line 2")

                listed = api.logs_list()
                self.assertTrue(listed["ok"])
                active_name = listed["active"]
                self.assertTrue(active_name.endswith(".txt"))
                self.assertEqual(len(listed["files"]), 1)
                self.assertEqual(listed["files"][0]["status"], "running")

                del_active = api.logs_delete(active_name)
                self.assertFalse(del_active["ok"])

                read_res = api.logs_read(active_name)
                self.assertTrue(read_res["ok"])
                self.assertIn("line 1", read_res["content"])
                self.assertIn("line 2", read_res["content"])

                api._finish_run_log("ok", "Completed")
                listed2 = api.logs_list()
                self.assertEqual(listed2["active"], "")
                self.assertEqual(listed2["files"][0]["status"], "ok")
                self.assertTrue(listed2["files"][0]["filename"].endswith("_OK.txt"))

                api._begin_run_log(serial="ABC123", options_dict={"wipe_data": False})
                api._queue_log("flash", "mid-flash")
                api.cleanup()

                listed3 = list_run_logs(api._logs_dir)
                self.assertEqual(len(listed3), 2)
                aborted = next(e for e in listed3 if e["filename"].endswith("_ABORTED.txt"))
                ok_read, body = read_run_log(api._logs_dir, aborted["filename"])
                self.assertTrue(ok_read)
                self.assertIn("mid-flash", body)
                self.assertIn("Status: ABORTED", body)
        finally:
            api.cleanup()


class LogStoreTests(unittest.TestCase):
    def test_run_log_session_lifecycle_and_listing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            s1 = RunLogSession(
                tmp,
                codename="thyme",
                device_name="Xiaomi 10S",
                serial="SER1",
                rom_name="rom.install",
                brand="xiaomi",
                options={"wipe_data": True},
            )
            s1.write("Step 1 ok")
            running_list = list_run_logs(tmp, active_filename=s1.filename)
            self.assertEqual(len(running_list), 1)
            self.assertEqual(running_list[0]["status"], "running")
            self.assertEqual(running_list[0]["codename"], "thyme")

            final1 = s1.finish("ok", "Done")
            self.assertTrue(final1.endswith("_OK.txt"))
            self.assertEqual(s1.finish("fail", "Ignored"), final1)

            ok, text1 = read_run_log(tmp, final1)
            self.assertTrue(ok)
            self.assertIn("Step 1 ok", text1)
            self.assertIn("Status: OK", text1)
            self.assertIn("Message: Done", text1)

            s2 = RunLogSession(tmp, codename="myron")
            s2.write("Boom line")
            final2 = s2.finish("fail", "Boom")
            self.assertTrue(final2.endswith("_FAIL.txt"))

            s3 = RunLogSession(tmp, codename="star")
            final3 = s3.finish("aborted", "Stopped")
            self.assertTrue(final3.endswith("_ABORTED.txt"))

            now = time.time()
            os.utime(os.path.join(tmp, final1), (now - 30, now - 30))
            os.utime(os.path.join(tmp, final2), (now - 20, now - 20))
            os.utime(os.path.join(tmp, final3), (now - 10, now - 10))

            entries = list_run_logs(tmp)
            self.assertEqual([e["filename"] for e in entries], [final3, final2, final1])
            self.assertEqual([e["status"] for e in entries], ["aborted", "fail", "ok"])

            self.assertFalse(read_run_log(tmp, "../outside.txt")[0])
            self.assertFalse(delete_run_log(tmp, "../outside.txt")[0])

            self.assertTrue(delete_run_log(tmp, final2)[0])
            self.assertEqual(len(list_run_logs(tmp)), 2)

            removed = clear_run_logs(tmp, keep_filename=final3)
            self.assertEqual(removed, 1)
            self.assertEqual([e["filename"] for e in list_run_logs(tmp)], [final3])


class TokenStoreOAuthTests(unittest.TestCase):
    @staticmethod
    def _write_client_secret(directory: str, payload: dict | None = None) -> str:
        path = os.path.join(directory, "client_secret.json")
        data = payload or {
            "installed": {
                "client_id": "test-client-id.apps.googleusercontent.com",
                "project_id": "test-project",
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_secret": "test-client-secret",
                "redirect_uris": ["http://localhost"],
            }
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path

    def test_load_oauth_client_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            valid_path = self._write_client_secret(tmp)
            client = load_oauth_client(valid_path)
            self.assertEqual(client["client_type"], "installed")
            self.assertEqual(client["client_id"], "test-client-id.apps.googleusercontent.com")
            self.assertEqual(client["client_secret"], "test-client-secret")

            bad_path = self._write_client_secret(tmp, {"foo": "bar"})
            with self.assertRaises(TokenError):
                load_oauth_client(bad_path)
            with self.assertRaises(TokenError):
                load_oauth_client(os.path.join(tmp, "missing.json"))

    def test_pkce_and_auth_url_parameters(self) -> None:
        verifier, challenge = build_pkce_pair()
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        self.assertEqual(challenge, expected)

        client = {
            "client_id": "cid-123",
            "client_secret": "csec-456",
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
            "client_type": "installed",
        }
        url = build_auth_url(client, "http://127.0.0.1:54321", "state-xyz", challenge)
        qs = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertEqual(qs["access_type"], ["offline"])
        self.assertEqual(qs["prompt"], ["consent"])
        self.assertEqual(qs["code_challenge_method"], ["S256"])
        self.assertEqual(qs["code_challenge"], [challenge])
        self.assertEqual(qs["state"], ["state-xyz"])
        self.assertIn("https://www.googleapis.com/auth/drive.readonly", qs["scope"][0])

    def test_login_and_save_loopback_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            secret_path = self._write_client_secret(tmp)
            dst_path = os.path.join(tmp, "token.enc")
            captured: dict = {}

            class FakeResponse:
                status_code = 200
                text = "{}"

                def json(self):
                    return {
                        "access_token": "ya29.fake-access",
                        "refresh_token": "1//fake-refresh",
                        "expires_in": 3600,
                        "scope": "https://www.googleapis.com/auth/drive.readonly",
                        "token_type": "Bearer",
                    }

            def mock_post(url: str, data: dict | None = None, timeout: float = 30.0):
                captured["token_url"] = url
                captured["post_data"] = dict(data or {})
                return FakeResponse()

            def trigger_callback(auth_url: str) -> None:
                captured["auth_url"] = auth_url
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(auth_url).query)
                redir = qs["redirect_uri"][0]
                state = qs["state"][0]

                def _worker() -> None:
                    with urllib.request.urlopen(f"{redir}/favicon.ico", timeout=3) as fav:
                        captured["fav_status"] = fav.status
                    cb = f"{redir}/?code=test-auth-code&state={urllib.parse.quote(state)}"
                    with urllib.request.urlopen(cb, timeout=3) as resp:
                        captured["cb_status"] = resp.status

                threading.Thread(target=_worker, daemon=True).start()

            out_path, token_dict = login_and_save(
                secret_path,
                dst_path,
                timeout=5.0,
                open_browser=False,
                http_post=mock_post,
                on_auth_url=trigger_callback,
            )

            self.assertEqual(out_path, dst_path)
            self.assertEqual(captured.get("fav_status"), 204)
            self.assertEqual(captured.get("cb_status"), 200)
            self.assertEqual(captured["post_data"]["code"], "test-auth-code")

            auth_qs = urllib.parse.parse_qs(urllib.parse.urlsplit(captured["auth_url"]).query)
            verifier = captured["post_data"]["code_verifier"]
            expected_challenge = (
                base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
                .rstrip(b"=")
                .decode("ascii")
            )
            self.assertEqual(auth_qs["code_challenge"][0], expected_challenge)
            self.assertEqual(token_dict["refresh_token"], "1//fake-refresh")

            with open(dst_path, "rb") as f:
                raw_enc = f.read()
            self.assertTrue(raw_enc.startswith(TOKEN_MAGIC))

            plain = load_token_bytes(dst_path)
            creds = _parse_token_blob(plain, dst_path)
            self.assertEqual(creds.refresh_token, "1//fake-refresh")
            self.assertEqual(creds.token, "ya29.fake-access")

    def test_login_failure_preserves_existing_token(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            secret_path = self._write_client_secret(tmp)
            dst_path = os.path.join(tmp, "token.enc")
            sentinel = b"keep-existing-token"
            with open(dst_path, "wb") as f:
                f.write(sentinel)

            def bad_state_cb(auth_url: str) -> None:
                redir = urllib.parse.parse_qs(urllib.parse.urlsplit(auth_url).query)["redirect_uri"][0]

                def _worker() -> None:
                    req = urllib.request.Request(f"{redir}/?code=abc&state=wrong-state")
                    try:
                        urllib.request.urlopen(req, timeout=3)
                    except urllib.error.HTTPError:
                        pass

                threading.Thread(target=_worker, daemon=True).start()

            with self.assertRaises(TokenError):
                login_and_save(
                    secret_path,
                    dst_path,
                    timeout=5.0,
                    open_browser=False,
                    on_auth_url=bad_state_cb,
                )
            with open(dst_path, "rb") as f:
                self.assertEqual(f.read(), sentinel)

            def good_cb(auth_url: str) -> None:
                qs = urllib.parse.parse_qs(urllib.parse.urlsplit(auth_url).query)
                redir = qs["redirect_uri"][0]
                state = qs["state"][0]

                def _worker() -> None:
                    cb = f"{redir}/?code=code-no-refresh&state={urllib.parse.quote(state)}"
                    with urllib.request.urlopen(cb, timeout=3):
                        pass

                threading.Thread(target=_worker, daemon=True).start()

            class NoRefreshResp:
                status_code = 200
                text = "{}"

                def json(self):
                    return {"access_token": "ya29.only-access"}

            with self.assertRaises(TokenError):
                login_and_save(
                    secret_path,
                    dst_path,
                    timeout=5.0,
                    open_browser=False,
                    http_post=lambda *a, **kw: NoRefreshResp(),
                    on_auth_url=good_cb,
                )
            with open(dst_path, "rb") as f:
                self.assertEqual(f.read(), sentinel)


class GDriveSearchTests(unittest.TestCase):
    def test_extract_os_version_and_query_split(self) -> None:
        self.assertEqual(
            extract_os_version(["AMETHYST", "OS3"], "HyperUR_AMETHYST_OS3.0.306.0.WOPCNXM.zip"),
            "OS3",
        )
        self.assertEqual(
            extract_os_version(["FUXI", "OS2"], "HyperUR_FUXI_OS2.0.215.0.VMCCNXM.zip"),
            "OS2",
        )
        self.assertEqual(
            extract_os_version(["AMETHYST"], "HyperUR_AMETHYST_OS3.0.306.0.WOPCNXM_16_16112026.zip"),
            "OS3",
        )
        self.assertEqual(
            extract_os_version(["HyperOS", "4", "AURORA"], "HyperOS_4_AURORA_OS4.0.2.0.XNACNXM.zip"),
            "OS4",
        )
        self.assertEqual(
            extract_os_version(["HyperOS", "1.5", "NEZHA"], "HyperOS_1.5_NEZHA.zip"),
            "OS1.5",
        )
        self.assertEqual(extract_os_version(["FUXI", "ColorOS 15"], "rom.zip"), "ColorOS 15")

        self.assertEqual(split_query_and_os_filters("fuxi"), (["fuxi"], []))
        self.assertEqual(split_query_and_os_filters("fuxi os2"), (["fuxi"], ["OS2"]))
        self.assertEqual(split_query_and_os_filters("amethyst, os3"), (["amethyst"], ["OS3"]))
        self.assertEqual(split_query_and_os_filters("os3"), (["os3"], []))

    def test_search_service_in_folder_scans_os_subfolders_skips_source_and_sorts(self) -> None:
        tree = {
            "root": [
                {"id": "d_ame", "name": "AMETHYST", "mimeType": API_FOLDER_MIME, "size": None, "modifiedTime": ""},
                {"id": "d_fuxi", "name": "FUXI", "mimeType": API_FOLDER_MIME, "size": None, "modifiedTime": ""},
                {"id": "d_duke", "name": "DUKE", "mimeType": API_FOLDER_MIME, "size": None, "modifiedTime": ""},
            ],
            "d_ame": [
                {"id": "d_ame_os3", "name": "OS3", "mimeType": API_FOLDER_MIME, "size": None, "modifiedTime": ""},
                {"id": "d_ame_src", "name": "Source", "mimeType": API_FOLDER_MIME, "size": None, "modifiedTime": ""},
                {
                    "id": "f_ame_old",
                    "name": "HyperUR_AMETHYST_OS3.0.306.0.WOPCNXM_16_16112026.zip",
                    "mimeType": "application/zip",
                    "size": "6000",
                    "modifiedTime": "2026-11-16T08:00:00Z",
                },
            ],
            "d_ame_os3": [
                {
                    "id": "f_ame_new",
                    "name": "HyperUR_AMETHYST_OS3.0.306.0.WOPCNXM_16_09122026.zip",
                    "mimeType": "application/zip",
                    "size": "6100",
                    "modifiedTime": "2026-12-09T08:00:00Z",
                },
            ],
            "d_ame_src": [
                {
                    "id": "f_src_zip",
                    "name": "amethyst_source_backup.zip",
                    "mimeType": "application/zip",
                    "size": "999",
                    "modifiedTime": "2026-12-10T00:00:00Z",
                },
            ],
            "d_fuxi": [
                {"id": "d_fuxi_os2", "name": "OS2", "mimeType": API_FOLDER_MIME, "size": None, "modifiedTime": ""},
                {"id": "d_fuxi_os3", "name": "OS3", "mimeType": API_FOLDER_MIME, "size": None, "modifiedTime": ""},
            ],
            "d_fuxi_os2": [
                {
                    "id": "f_fuxi_os2",
                    "name": "HyperUR_FUXI_OS2.0.215.0.VMCCNXM_15_09122026.zip",
                    "mimeType": "application/zip",
                    "size": "5000",
                    "modifiedTime": "2026-12-09T08:00:00Z",
                },
            ],
            "d_fuxi_os3": [
                {
                    "id": "f_fuxi_os3",
                    "name": "HyperUR_FUXI_OS3.0.310.0.WMCCNXM_16_08122026.zip",
                    "mimeType": "application/zip",
                    "size": "5500",
                    "modifiedTime": "2026-12-08T08:00:00Z",
                },
            ],
            "d_duke": [
                {
                    "id": "f_duke",
                    "name": "HyperUR_DUKE_OS3.0.1.0.zip",
                    "mimeType": "application/zip",
                    "size": "4000",
                    "modifiedTime": "2026-12-01T00:00:00Z",
                },
            ],
        }
        parents_map: dict[str, dict] = {"root": {"id": "root", "name": "HYPERUR", "parents": []}}
        all_items: list[dict] = []
        for parent_id, children in tree.items():
            for item in children:
                all_items.append(item)
                parents_map[item["id"]] = {"id": item["id"], "name": item["name"], "parents": [parent_id]}

        client = GDriveClient()

        def fake_service_list(query: str, page_token=None, cancel=None):
            needle = query.split("name contains '", 1)[1].split("'", 1)[0].lower()
            folders_only = API_FOLDER_MIME in query
            matched = []
            for item in all_items:
                if folders_only and item["mimeType"] != API_FOLDER_MIME:
                    continue
                if needle in item["name"].lower():
                    matched.append(item)
            return {"files": matched}

        def fake_list_entries(folder_id: str):
            return [GDriveClient._entry_from_service(i) for i in tree.get(folder_id, [])]

        with (
            patch.object(client, "_has_token", return_value=True),
            patch.object(client, "_service_list", side_effect=fake_service_list),
            patch.object(client, "list_entries", side_effect=fake_list_entries),
            patch.object(client, "_get_meta", side_effect=lambda fid: parents_map.get(fid, {})),
        ):
            ame_results = client.search_roms(["amethyst"], folder_id="root")
            self.assertEqual(
                [r["name"] for r in ame_results],
                [
                    "HyperUR_AMETHYST_OS3.0.306.0.WOPCNXM_16_09122026.zip",
                    "HyperUR_AMETHYST_OS3.0.306.0.WOPCNXM_16_16112026.zip",
                ],
            )
            self.assertEqual([r["path"] for r in ame_results], ["AMETHYST/OS3", "AMETHYST"])
            self.assertEqual([r["os_version"] for r in ame_results], ["OS3", "OS3"])

            fuxi_results = client.search_roms(["fuxi"], folder_id="root")
            self.assertEqual([r["os_version"] for r in fuxi_results], ["OS3", "OS2"])
            self.assertEqual([r["path"] for r in fuxi_results], ["FUXI/OS3", "FUXI/OS2"])

            fuxi_os2 = client.search_roms(["fuxi"], folder_id="root", os_filters=["OS2"])
            self.assertEqual(len(fuxi_os2), 1)
            self.assertEqual(fuxi_os2[0]["path"], "FUXI/OS2")

            self.assertEqual(client.search_roms(["uke"], folder_id="root"), [])

    def test_format_romlib_entries_preserves_os_version(self) -> None:
        formatted = AppApi._format_romlib_entries([
            {
                "id": "1",
                "name": "HyperUR_AMETHYST_OS3.0.306.0.zip",
                "path": "AMETHYST/OS3",
                "os_version": "OS3",
                "size": 1024,
            }
        ])
        self.assertEqual(formatted[0]["os_version"], "OS3")
        self.assertEqual(formatted[0]["path"], "AMETHYST/OS3")
        self.assertEqual(formatted[0]["size_text"], "1.0 KB")


class BuildScriptTests(unittest.TestCase):
    def test_build_command_platform_hidden_imports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_web_dist = os.path.join(tmp, "web_dist")
            fake_hooks = os.path.join(tmp, "hooks")
            os.makedirs(fake_web_dist, exist_ok=True)
            os.makedirs(fake_hooks, exist_ok=True)
            with patch.object(build, "WEB_DIST", fake_web_dist), patch.object(build, "HOOKS_DIR", fake_hooks):
                with patch.object(build, "get_os", return_value="windows"):
                    win_cmd = build.build_command()
                self.assertIn("webview.platforms.edgechromium", win_cmd)
                self.assertNotIn("gi", win_cmd)
                self.assertNotIn("objc", win_cmd)
                self.assertNotIn("--strip", win_cmd)
                self.assertIn("--icon", win_cmd)
                self.assertIn(os.path.join(build.ROOT, "logo.ico"), win_cmd)

                with patch.object(build, "get_os", return_value="linux"):
                    lin_cmd = build.build_command()
                self.assertIn("webview.platforms.gtk", lin_cmd)
                self.assertIn("gi.repository.WebKit2", lin_cmd)
                self.assertIn("--additional-hooks-dir", lin_cmd)
                self.assertIn("--strip", lin_cmd)

                with patch.object(build, "get_os", return_value="macos"):
                    mac_cmd = build.build_command()
                self.assertIn("webview.platforms.cocoa", mac_cmd)
                self.assertIn("WebKit", mac_cmd)
                self.assertIn("--osx-bundle-identifier", mac_cmd)
                self.assertNotIn("--strip", mac_cmd)
                self.assertIn("--icon", mac_cmd)
                self.assertIn(os.path.join(build.ROOT, "logo.icns"), mac_cmd)

    def test_resolve_window_icon_platform_preference(self) -> None:
        if sys.platform == "win32":
            with patch("ctypes.windll.user32.ShowWindow"):
                import app as app_entry
        else:
            import app as app_entry

        with tempfile.TemporaryDirectory() as tmp:
            ico_path = os.path.join(tmp, "logo.ico")
            png_path = os.path.join(tmp, "logo.png")
            for p in (ico_path, png_path):
                with open(p, "wb") as fh:
                    fh.write(b"icon")

            self.assertEqual(app_entry._resolve_window_icon(tmp, platform="win32"), ico_path)
            self.assertEqual(app_entry._resolve_window_icon(tmp, platform="linux"), png_path)
            self.assertEqual(app_entry._resolve_window_icon(tmp, platform="darwin"), png_path)

    def test_windows_packaging_collects_pythonnet_and_writes_exe_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_web_dist = os.path.join(tmp, "web_dist")
            out_dir = os.path.join(tmp, "dist_win")
            os.makedirs(fake_web_dist, exist_ok=True)
            with (
                patch.object(build, "WEB_DIST", fake_web_dist),
                patch.object(build, "get_os", return_value="windows"),
            ):
                win_cmd = build.build_command()
                cfg_path = build.write_windows_exe_config(out_dir)

            pairs = list(zip(win_cmd, win_cmd[1:]))
            self.assertIn(("--collect-all", "pythonnet"), pairs)
            self.assertIn(("--collect-all", "clr_loader"), pairs)
            self.assertEqual(cfg_path, os.path.join(out_dir, f"{build.APP_NAME}.exe.config"))
            with open(cfg_path, "r", encoding="utf-8") as fh:
                xml = fh.read()
            self.assertIn('<loadFromRemoteSources enabled="true" />', xml)

    def test_sign_macos_bundle_signs_macho_and_app_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app_bundle = os.path.join(tmp, "URTools.app")
            pt_dir = os.path.join(app_bundle, "Contents", "MacOS", "platform-tools")
            os.makedirs(pt_dir, exist_ok=True)
            adb_path = os.path.join(pt_dir, "adb")
            notice_path = os.path.join(pt_dir, "NOTICE.txt")
            with open(adb_path, "wb") as fh:
                fh.write(b"\xcf\xfa\xed\xfe" + b"\x00" * 16)
            with open(notice_path, "w", encoding="utf-8") as fh:
                fh.write("license text")

            with (
                patch.object(build, "get_os", return_value="macos"),
                patch.object(build.shutil, "which", return_value="/usr/bin/codesign"),
                patch.object(build.subprocess, "call", return_value=0) as call_mock,
            ):
                self.assertTrue(build.sign_macos_bundle(app_bundle))

            calls = [c.args[0] for c in call_mock.call_args_list]
            self.assertEqual(
                calls,
                [
                    ["/usr/bin/codesign", "--force", "--sign", "-", adb_path],
                    ["/usr/bin/codesign", "--force", "--deep", "--sign", "-", app_bundle],
                ],
            )

    def test_app_webview2_detection_and_startup_guards(self) -> None:
        if sys.platform == "win32":
            with patch("ctypes.windll.user32.ShowWindow"):
                import app as app_entry
        else:
            import app as app_entry

        class _FakeKey:
            def __init__(self, value: str) -> None:
                self._value = value

            def __enter__(self) -> "_FakeKey":
                return self

            def __exit__(self, *args: object) -> None:
                pass

        class _FakeWinreg:
            HKEY_LOCAL_MACHINE = 1
            HKEY_CURRENT_USER = 2
            KEY_READ = 1

            def __init__(self, entries: dict[tuple[int, str], str]) -> None:
                self._entries = entries

            def OpenKey(self, hive: int, subkey: str, _reserved: int, _access: int) -> _FakeKey:
                if (hive, subkey) not in self._entries:
                    raise FileNotFoundError(subkey)
                return _FakeKey(self._entries[(hive, subkey)])

            def QueryValueEx(self, key: _FakeKey, _name: str) -> tuple[str, int]:
                return (key._value, 1)

        guid = app_entry.WEBVIEW2_RUNTIME_GUID
        user_key = rf"Software\Microsoft\EdgeUpdate\Clients\{guid}"
        wow_key = rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"

        self.assertIsNone(app_entry._get_webview2_version(_FakeWinreg({})))
        self.assertIsNone(app_entry._get_webview2_version(_FakeWinreg({(2, user_key): "0.0.0.0"})))
        self.assertEqual(
            app_entry._get_webview2_version(_FakeWinreg({(1, wow_key): "0.0.0.0", (2, user_key): "131.0.2903.86"})),
            "131.0.2903.86",
        )

        msg_pn = app_entry._format_startup_error(
            RuntimeError("Failed to resolve Python.Runtime.Loader.Initialize from Python.Runtime.dll"),
            "C:\\logs\\startup.log",
        )
        self.assertIn("Unblock-File", msg_pn)
        self.assertIn("C:\\logs\\startup.log", msg_pn)

        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(app_entry._is_writable_dir(tmp))
            self.assertEqual(os.listdir(tmp), [])

            with (
                patch.object(app_entry, "_setup_startup_log", return_value=os.path.join(tmp, "startup.log")),
                patch.object(app_entry, "init_translator"),
                patch.object(app_entry, "_base_dir", return_value=tmp),
                patch.object(app_entry, "_resolve_web_entry", return_value=os.path.join(tmp, "index.html")),
                patch.object(app_entry, "_webview_storage_dir", return_value=tmp),
                patch.object(app_entry.sys, "platform", "win32"),
                patch.object(app_entry, "_get_webview2_version", return_value=None),
                patch.object(app_entry, "_show_native_error") as err_mock,
                patch.object(app_entry.webview, "start") as start_mock,
            ):
                app_entry.main()

            self.assertEqual(start_mock.call_count, 0)
            self.assertEqual(err_mock.call_count, 1)
            self.assertEqual(err_mock.call_args.kwargs.get("open_url"), app_entry.WEBVIEW2_DOWNLOAD_URL)

    def test_build_command_excludes_allow_runtime_imports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_web_dist = os.path.join(tmp, "web_dist")
            os.makedirs(fake_web_dist, exist_ok=True)
            with patch.object(build, "WEB_DIST", fake_web_dist):
                cmd = build.build_command()

        excluded: list[str] = []
        for idx, token in enumerate(cmd):
            if token == "--exclude-module" and idx + 1 < len(cmd):
                excluded.append(cmd[idx + 1])

        self.assertNotIn("unittest", excluded)

        probe = (
            "import json, sys\n"
            f"blocked = set({excluded!r})\n"
            "class _Blocker:\n"
            "    def find_spec(self, fullname, path, target=None):\n"
            "        top = fullname.split('.')[0]\n"
            "        if top in blocked:\n"
            "            raise ModuleNotFoundError(f'No module named {top!r}', name=top)\n"
            "        return None\n"
            "sys.meta_path.insert(0, _Blocker())\n"
            "import googleapiclient.discovery, googleapiclient.http, google_auth_httplib2\n"
            "import google.auth.transport.requests, google.oauth2.credentials\n"
            "import py7zr, cryptography.fernet, bridge.api\n"
            "creds = google.oauth2.credentials.Credentials(token='fake')\n"
            "svc = googleapiclient.discovery.build('drive', 'v3', credentials=creds, cache_discovery=False)\n"
            "assert hasattr(svc, 'files')\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", probe],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

    def test_prune_discovery_docs_keeps_only_drive_v3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docs_dir = os.path.join(
                tmp, "URTools", "_internal", "googleapiclient", "discovery_cache", "documents"
            )
            os.makedirs(docs_dir, exist_ok=True)
            for name in ("drive.v3.json", "drive.v2.json", "youtube.v3.json"):
                with open(os.path.join(docs_dir, name), "w", encoding="utf-8") as fh:
                    fh.write("{}")

            removed, freed = build.prune_discovery_docs(tmp)
            self.assertEqual(removed, 2)
            self.assertGreater(freed, 0)
            self.assertEqual(os.listdir(docs_dir), ["drive.v3.json"])

    def test_prune_linux_icons_removes_ubuntu_themes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            icons_root = os.path.join(tmp, "URTools", "_internal", "share", "icons")
            keep_adwaita = os.path.join(icons_root, "Adwaita", "16x16")
            keep_hicolor = os.path.join(icons_root, "hicolor")
            drop_humanity = os.path.join(icons_root, "Humanity", "actions")
            drop_cursors = os.path.join(icons_root, "Adwaita", "cursors")
            for p in (keep_adwaita, keep_hicolor, drop_humanity, drop_cursors):
                os.makedirs(p, exist_ok=True)
            with open(os.path.join(keep_adwaita, "icon.png"), "wb") as fh:
                fh.write(b"png")
            with open(os.path.join(keep_hicolor, "index.theme"), "w", encoding="utf-8") as fh:
                fh.write("[Icon Theme]")
            with open(os.path.join(drop_humanity, "a.svg"), "w", encoding="utf-8") as fh:
                fh.write("<svg/>")
            with open(os.path.join(drop_cursors, "wait"), "wb") as fh:
                fh.write(b"xcursor" * 10)

            removed, freed = build.prune_linux_icons(tmp)
            self.assertEqual(removed, 2)
            self.assertGreater(freed, 0)
            self.assertFalse(os.path.exists(os.path.join(icons_root, "Humanity")))
            self.assertFalse(os.path.exists(drop_cursors))
            self.assertTrue(os.path.isfile(os.path.join(keep_adwaita, "icon.png")))
            self.assertTrue(os.path.isfile(os.path.join(keep_hicolor, "index.theme")))


class TelegramUploadTests(unittest.TestCase):
    def test_normalize_chat_id_and_redact_token(self) -> None:
        self.assertEqual(normalize_chat_id("--1003894605344"), "-1003894605344")
        self.assertEqual(normalize_chat_id(" -1003894605344 "), "-1003894605344")
        self.assertEqual(normalize_chat_id("@urtools_channel"), "@urtools_channel")

        secret = "123456:ABCDEF_secret"
        msg = f"Failed POST https://api.telegram.org/bot{secret}/sendDocument"
        self.assertNotIn(secret, redact_token(msg, secret))
        self.assertIn("<REDACTED>", redact_token(msg, secret))

    def test_upload_direct_and_split_parts(self) -> None:
        class _FakeResponse:
            status_code = 200
            ok = True
            text = '{"ok": true}'

            def json(self) -> dict[str, object]:
                return {"ok": True, "result": {}}

        class _FakeSession:
            def __init__(self) -> None:
                self.calls: list[tuple[str, dict[str, object], str | None, bytes | None]] = []

            def post(self, url: str, data=None, files=None, timeout=None):  # type: ignore[no-untyped-def]
                method = url.rsplit("/", 1)[-1]
                doc_name = None
                doc_bytes = None
                if files and "document" in files:
                    doc_name, stream = files["document"]
                    doc_bytes = stream.read()
                self.calls.append((method, dict(data or {}), doc_name, doc_bytes))
                return _FakeResponse()

            def close(self) -> None:
                pass

        with tempfile.TemporaryDirectory() as tmp:
            small_path = os.path.join(tmp, "a_small.zip")
            large_path = os.path.join(tmp, "b_large.tar.gz")
            small_bytes = b"small-archive-payload"
            large_bytes = os.urandom(250)
            with open(small_path, "wb") as fh:
                fh.write(small_bytes)
            with open(large_path, "wb") as fh:
                fh.write(large_bytes)

            sess = _FakeSession()
            uploaded = upload_artifacts(
                "999:FAKE_TOKEN",
                "--1003894605344",
                [large_path, small_path],
                ref="main",
                sha="abcdef1234567",
                run_url="https://github.com/org/repo/actions/runs/1",
                max_direct_bytes=120,
                split_part_bytes=100,
                session=sess,
            )

            self.assertEqual(
                uploaded,
                [
                    "a_small.zip",
                    "b_large.tar.gz.001",
                    "b_large.tar.gz.002",
                    "b_large.tar.gz.003",
                ],
            )
            self.assertEqual([c[0] for c in sess.calls], ["sendMessage"] + ["sendDocument"] * 4)
            self.assertEqual(sess.calls[0][1]["chat_id"], "-1003894605344")
            self.assertEqual(sess.calls[1][3], small_bytes)

            part_calls = sess.calls[2:]
            self.assertIn("Part 1/3", str(part_calls[0][1]["caption"]))
            self.assertIn("Part 2/3", str(part_calls[1][1]["caption"]))
            self.assertIn("Part 3/3", str(part_calls[2][1]["caption"]))
            reassembled = b"".join(c[3] or b"" for c in part_calls)
            self.assertEqual(reassembled, large_bytes)


class FlashWorkerNoiseFilterTests(unittest.TestCase):
    def test_is_harmless_fastboot_noise(self) -> None:
        harmless = [
            "Invalid sparse file format at header magic",
            "Fetching super (offset=0, size=100000)             FAILED (fetch:super:0x00000000:0x00100000 request failed: remote: 'unknown command')",
            "Failed to fetch first 1048576 bytes of super partition",
            "Failed to fetch first 1048576 bytes of super partition.",
        ]
        for line in harmless:
            with self.subTest(harmless=line):
                self.assertTrue(FlashWorker._is_harmless_fastboot_noise(line))

        real_lines = [
            "Sending 'abl_a' (328 KB)                           OKAY [  0.009s]",
            "Writing 'abl_a'                                    OKAY [  0.049s]",
            "FAILED (remote: 'unknown command')",
            "FAILED (remote: 'Flashing is not allowed in Lock State')",
            "FAILED (fetch:super:0x00000000:0x00100000 request failed: USB error)",
            "fastboot: error: Command failed",
        ]
        for line in real_lines:
            with self.subTest(real=line):
                self.assertFalse(FlashWorker._is_harmless_fastboot_noise(line))

    def test_stream_output_filters_harmless_noise_and_keeps_sparse_and_real_errors(self) -> None:
        worker = FlashWorker(
            _DummyManager(),  # type: ignore[arg-type]
            [{"name": "Flash super", "type": "FASTBOOT", "args": ["flash", "super", "super.img"]}],
        )
        logs: list[str] = []
        sparse_events: list[tuple[int, str, int, int]] = []
        worker.log_signal.connect(logs.append)
        worker.sparse_signal.connect(lambda idx, part, cur, tot: sparse_events.append((idx, part, cur, tot)))

        stderr_text = "\n".join([
            "Invalid sparse file format at header magic",
            "Fetching super (offset=0, size=100000)             FAILED (fetch:super:0x00000000:0x00100000 request failed: remote: 'unknown command')",
            "Failed to fetch first 1048576 bytes of super partition",
            "Sending sparse 'super' 1/16 (734944 KB)            OKAY [ 18.253s]",
            "Sending 'abl_a' (328 KB)                           OKAY [  0.009s]",
            "Writing 'abl_a'                                    OKAY [  0.049s]",
            "FAILED (remote: 'Flashing is not allowed in Lock State')",
        ]) + "\n"

        class _FakeProc:
            def __init__(self) -> None:
                self.stdout = io.StringIO("")
                self.stderr = io.StringIO(stderr_text)
                self.returncode = 0

            def poll(self) -> int:
                return 0

            def wait(self, timeout: float | None = None) -> int:
                return 0

        rc = worker._stream_output(_FakeProc())
        self.assertEqual(rc, 0)

        combined = "\n".join(logs)
        self.assertNotIn("Invalid sparse file", combined)
        self.assertNotIn("fetch:super:", combined)
        self.assertNotIn("Failed to fetch first", combined)
        self.assertIn("Sending sparse 'super' 1/16", combined)
        self.assertIn("Sending 'abl_a'", combined)
        self.assertIn("Writing 'abl_a'", combined)
        self.assertIn("FAILED (remote: 'Flashing is not allowed in Lock State')", combined)
        self.assertEqual(sparse_events, [(0, "super", 1, 16)])


if __name__ == "__main__":
    unittest.main()
