"""Unit tests for pure-Python core/ refactoring, ROM planning, terminal runner, and PyWebView bridge."""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest

from core.adb_fastboot import ADBFastbootManager
from core.events import Signal, WorkerThread, signal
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
from core.translator import get_language, set_language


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


class BridgeSmokeTests(unittest.TestCase):
    def test_bridge_state_and_language_sync(self) -> None:
        from bridge.api import AppApi

        prev_lang = get_language()
        api = AppApi()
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


if __name__ == "__main__":
    unittest.main()
