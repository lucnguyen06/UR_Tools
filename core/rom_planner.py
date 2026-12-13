"""Pure-Python ROM parsing, image scanning, safety checks, and flash step planning."""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from core.archive import guess_rom_dirs
from core.translator import tr

# Bật/tắt bước xác thực OTP trước khi flash ROM
OTP_FLASH_VERIFICATION = False

# Các phân vùng KHÔNG thêm hậu tố _a/_b
NO_SLOT_PARTITIONS = {"cust", "super", "userdata", "metadata", "frp"}

# Các phân vùng liên quan đến LK (Little Kernel / Bootloader)
LK_PARTITIONS = {"lk", "lk2", "lk_a", "lk_b"}

# Phân vùng không bắt buộc: flash lỗi thì chỉ ghi log rồi chạy tiếp
OPTIONAL_PARTITIONS = {"cust", "preloader_raw"}

# preloader_raw.img được nạp vào các đích này (tuỳ máy có phân vùng nào)
PRELOADER_RAW_TARGETS = ["preloader_a", "preloader_b", "preloader1", "preloader2"]

# Phân vùng preloader: bật "Skip Preloader" thì bỏ qua hoàn toàn
PRELOADER_PARTITIONS = {
    "preloader",
    "preloader_raw",
    "preloader_a",
    "preloader_b",
    "preloader1",
    "preloader2",
}

# Phân vùng modem / baseband: bật "Skip Modem" thì bỏ qua hoàn toàn
MODEM_PARTITIONS = {
    "modem",
    "modem_a",
    "modem_b",
    "modemfirmware",
    "modemfirmware_a",
    "modemfirmware_b",
}

IMAGE_EXTENSIONS = (".img", ".bin", ".mbn", ".elf")

# Codename ngắn dưới ngưỡng này thì không so kiểu tiền tố, tránh khớp nhầm
MIN_CODENAME_PREFIX = 4


@dataclass
class FlashOptions:
    wipe_data: bool = False
    erase_frp: bool = False
    skip_firmware: bool = False
    skip_lk: bool = False
    skip_preloader: bool = False
    skip_modem: bool = False
    auto_reboot: bool = True
    fix_fake_lock: bool = False
    fix_fastbootd: bool = False

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> FlashOptions:
        raw = raw or {}
        wipe = bool(raw.get("wipe_data", False))
        return cls(
            wipe_data=wipe,
            erase_frp=bool(raw.get("erase_frp", False)) and wipe,
            skip_firmware=bool(raw.get("skip_firmware", False)),
            skip_lk=bool(raw.get("skip_lk", False)),
            skip_preloader=bool(raw.get("skip_preloader", False)),
            skip_modem=bool(raw.get("skip_modem", False)),
            auto_reboot=bool(raw.get("auto_reboot", True)),
            fix_fake_lock=bool(raw.get("fix_fake_lock", False)),
            fix_fastbootd=bool(raw.get("fix_fastbootd", False)),
        )


@dataclass
class RomPackage:
    source_path: str
    rom_dir: str
    is_folder: bool = False
    brand: str = "xiaomi"
    codename: str = ""
    codenames: list[str] = field(default_factory=list)
    metadata: list[dict[str, Any]] = field(default_factory=list)
    rom_dirs: dict[str, str] = field(default_factory=dict)
    images: list[dict[str, Any]] = field(default_factory=list)
    total_size_bytes: int = 0
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _extract_metadata(data: dict[str, Any]) -> list[dict[str, Any]]:
    skip = ("directory", "firmware", "images", "system")
    sections: list[dict[str, Any]] = []
    for section, content in data.items():
        if section.lower() in skip:
            continue
        items: list[dict[str, str]] = []
        if isinstance(content, dict):
            for k, v in content.items():
                if k.lower() in skip:
                    continue
                val_str = ", ".join(str(x) for x in v) if isinstance(v, list) else str(v)
                items.append({"key": str(k), "label": tr(str(k)), "value": val_str})
        else:
            val_str = ", ".join(str(x) for x in content) if isinstance(content, list) else str(content)
            items.append({"key": str(section), "label": tr(str(section)), "value": val_str})
        sections.append({"section": str(section), "label": tr(str(section)), "items": items})
    return sections


def scan_rom_images(rom_dirs_dict: dict[str, str] | str) -> list[dict[str, Any]]:
    """Quét toàn bộ image phân vùng trong các thư mục ROM theo thứ tự ưu tiên."""
    if isinstance(rom_dirs_dict, str):
        rom_dirs_dict = {"directory": rom_dirs_dict}

    folder_order = ["firmware", "images", "system", "directory"]
    all_images: list[dict[str, Any]] = []
    seen_partitions: set[str] = set()

    for ftype in folder_order:
        folder_path = rom_dirs_dict.get(ftype)
        if not folder_path or not os.path.isdir(folder_path):
            continue

        folder_images: dict[str, dict[str, Any]] = {}
        try:
            for fname in os.listdir(folder_path):
                if fname.lower().endswith(IMAGE_EXTENSIONS):
                    part = os.path.splitext(fname)[0]
                    part_lower = part.lower()
                    if part_lower not in seen_partitions:
                        full_path = os.path.join(folder_path, fname)
                        try:
                            size_bytes = os.path.getsize(full_path)
                        except OSError:
                            size_bytes = 0
                        folder_images[part_lower] = {
                            "partition": part,
                            "path": full_path,
                            "name": fname,
                            "folder_type": ftype,
                            "size_bytes": size_bytes,
                            "is_lk": part_lower in LK_PARTITIONS,
                            "is_preloader": part_lower in PRELOADER_PARTITIONS,
                            "is_modem": part_lower in MODEM_PARTITIONS,
                            "is_optional": part_lower in OPTIONAL_PARTITIONS,
                        }
        except OSError:
            pass

        sorted_folder = sorted(folder_images.values(), key=lambda img: img["partition"].lower())
        for img in sorted_folder:
            seen_partitions.add(img["partition"].lower())
            all_images.append(img)

    return all_images


def load_rom_folder(folder_path: str) -> RomPackage:
    """Nạp thẳng thư mục ROM đã giải nén (không kèm file .install)."""
    folder_path = os.path.abspath(folder_path)
    rom_dirs = guess_rom_dirs(folder_path)
    images = scan_rom_images(rom_dirs)
    total_size = sum(img.get("size_bytes", 0) for img in images)
    return RomPackage(
        source_path=folder_path,
        rom_dir=folder_path,
        is_folder=True,
        brand="xiaomi",
        codename="",
        codenames=[],
        metadata=[],
        rom_dirs=rom_dirs,
        images=images,
        total_size_bytes=total_size,
    )


def parse_rom_config(file_path: str) -> RomPackage:
    """Đọc file cấu hình .install và quét danh sách phân vùng đi kèm."""
    file_path = os.path.abspath(file_path)
    base_dir = os.path.dirname(file_path)

    if not file_path.lower().endswith(".install"):
        return RomPackage(
            source_path=file_path,
            rom_dir=base_dir,
            error=tr("Only .install config files and ROM archives are supported."),
        )

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        rom_dirs_from_json: dict[str, str] = {}
        brand = "xiaomi"
        codenames: list[str] = []

        for section, content in data.items():
            sec_lower = section.lower()
            if sec_lower == "brand":
                brand = str(content).lower()

            if sec_lower.startswith("codename"):
                if isinstance(content, list):
                    codenames.extend(str(c).lower() for c in content)
                else:
                    codenames.append(str(content).lower())

            if sec_lower == "rom" and isinstance(content, dict):
                rom_type = str(content.get("Type", "")).lower()
                if "hyperos" in rom_type or "miui" in rom_type:
                    brand = "xiaomi"

            if sec_lower in ("directory", "firmware", "images", "system"):
                if isinstance(content, dict):
                    for sub_key, sub_val in content.items():
                        if sub_key.lower() in ("firmware", "images", "system"):
                            rom_dirs_from_json[sub_key.lower()] = str(sub_val)
                else:
                    rom_dirs_from_json[sec_lower] = str(content)
                continue

            if isinstance(content, dict):
                for k, v in content.items():
                    kl = k.lower()
                    if kl == "brand":
                        brand = str(v).lower()
                    if kl.startswith("codename"):
                        if isinstance(v, list):
                            codenames.extend(str(c).lower() for c in v)
                        else:
                            codenames.append(str(v).lower())
                    if kl in ("directory", "firmware", "images", "system"):
                        rom_dirs_from_json[kl] = str(v)

        codenames = [c for c in codenames if c]
        primary_codename = codenames[0] if codenames else ""

        rom_dirs: dict[str, str] = {}
        for key in ("firmware", "images", "system", "directory"):
            if key in rom_dirs_from_json and rom_dirs_from_json[key]:
                val = str(rom_dirs_from_json[key])
                rom_dirs[key] = val if os.path.isabs(val) else os.path.join(base_dir, val)

        if not rom_dirs:
            rom_dirs = guess_rom_dirs(base_dir)

        images = scan_rom_images(rom_dirs)
        total_size = sum(img.get("size_bytes", 0) for img in images)

        return RomPackage(
            source_path=file_path,
            rom_dir=base_dir,
            is_folder=False,
            brand=brand,
            codename=primary_codename,
            codenames=codenames,
            metadata=_extract_metadata(data),
            rom_dirs=rom_dirs,
            images=images,
            total_size_bytes=total_size,
        )
    except Exception as exc:
        rom_dirs = {"directory": base_dir}
        images = scan_rom_images(rom_dirs)
        return RomPackage(
            source_path=file_path,
            rom_dir=base_dir,
            rom_dirs=rom_dirs,
            images=images,
            total_size_bytes=sum(img.get("size_bytes", 0) for img in images),
            error=tr("Error reading config file: {0}").format(exc),
        )


def is_skipped_by_options(partition: str, options: FlashOptions) -> bool:
    part_lower = (partition or "").lower()
    if part_lower in PRELOADER_PARTITIONS and options.skip_preloader:
        return True
    if part_lower in MODEM_PARTITIONS and options.skip_modem:
        return True
    if part_lower in LK_PARTITIONS and options.skip_lk:
        return True
    return False


def filter_flash_images(
    images: list[dict[str, Any]],
    options: FlashOptions,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Tách danh sách image sẽ flash và danh sách bị bỏ qua theo tuỳ chọn."""
    selected: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for img in images:
        if options.skip_firmware and (img.get("folder_type", "").lower() == "firmware"):
            skipped.append(img)
            continue
        if is_skipped_by_options(img.get("partition", ""), options):
            skipped.append(img)
            continue
        selected.append(img)
    return selected, skipped


def detect_lk_partitions(images: list[dict[str, Any]], options: FlashOptions) -> list[str]:
    """Liệt kê tên phân vùng LK còn nằm trong danh sách sẽ flash."""
    selected, _ = filter_flash_images(images, options)
    return [img["partition"] for img in selected if img["partition"].lower() in LK_PARTITIONS]


def codename_matches(device_codename: str, rom_codename: str) -> bool:
    """So khớp codename kiểu tiền tố tối thiểu 4 ký tự ('myron' == 'myroneea')."""
    device = re.sub(r"[^a-z0-9]", "", (device_codename or "").lower())
    rom = re.sub(r"[^a-z0-9]", "", (rom_codename or "").lower())
    if not device or not rom:
        return True
    if device == rom:
        return True
    shorter, longer = sorted((device, rom), key=len)
    return len(shorter) >= MIN_CODENAME_PREFIX and longer.startswith(shorter)


def parse_lock_state(text: str) -> bool | None:
    """'Unlocked ✔' → True, 'Locked 🔒' → False, còn lại → None."""
    value = (text or "").strip().lower()
    if value.startswith("unlocked"):
        return True
    if value.startswith("locked"):
        return False
    return None


def check_mode_requirement(brand: str, is_userspace: bool, options: FlashOptions) -> str | None:
    """Kiểm tra máy có cần chuyển sang 'bootloader' hoặc 'fastbootd' trước khi flash không."""
    brand_lower = (brand or "xiaomi").lower()
    fixes_checked = options.fix_fake_lock or options.fix_fastbootd
    if brand_lower != "oplus" and is_userspace:
        return "bootloader"
    if brand_lower == "oplus":
        if fixes_checked and is_userspace:
            return "bootloader"
        if not fixes_checked and not is_userspace:
            return "fastbootd"
    return None


def build_flash_args(
    partition: str,
    path: str,
    brand: str = "xiaomi",
    folder_type: str = "directory",
) -> list[dict[str, Any]]:
    """Tạo danh sách lệnh fastboot cho một phân vùng."""
    part_lower = partition.lower()
    steps: list[dict[str, Any]] = []

    if part_lower == "preloader_raw":
        for target in PRELOADER_RAW_TARGETS:
            steps.append({
                "name": f"Flash {target}",
                "type": "FASTBOOT",
                "args": ["flash", target, path],
            })
    elif part_lower == "super":
        steps.append({
            "name": f"Flash {partition}",
            "type": "FASTBOOT",
            "args": ["flash", partition, path],
        })
    elif part_lower in NO_SLOT_PARTITIONS:
        steps.append({
            "name": f"Flash {partition}",
            "type": "FASTBOOT",
            "args": ["flash", partition, path],
        })
    else:
        if brand == "oplus" and folder_type == "firmware":
            steps.append({
                "name": f"Flash {partition} (All Slots)",
                "type": "FASTBOOT",
                "args": ["--slot=all", "flash", partition, path],
            })
        elif brand == "oplus" and folder_type == "system":
            steps.append({
                "name": f"Flash {partition}",
                "type": "FASTBOOT",
                "args": ["flash", partition, path],
            })
        else:
            steps.append({
                "name": f"Flash {partition}_a",
                "type": "FASTBOOT",
                "args": ["flash", f"{partition}_a", path],
            })
            steps.append({
                "name": f"Flash {partition}_b",
                "type": "FASTBOOT",
                "args": ["flash", f"{partition}_b", path],
            })

    if part_lower in OPTIONAL_PARTITIONS:
        for step in steps:
            step["optional"] = True

    return steps


def _collect_fix_parts(pkg: RomPackage, options: FlashOptions) -> list[tuple[str, str]]:
    vboot_path = os.path.join(pkg.rom_dirs.get("images", ""), "vendorboot_stk.img")
    fw_dir = pkg.rom_dirs.get("firmware", "")
    fix_parts: list[tuple[str, str]] = []
    if not options.fix_fake_lock:
        fix_parts.append(("vendor_boot", vboot_path))
    if not options.skip_firmware:
        fix_parts.extend([
            ("vbmeta", os.path.join(fw_dir, "vbmeta.img")),
            ("vbmeta_system", os.path.join(fw_dir, "vbmeta_system.img")),
            ("vbmeta_vendor", os.path.join(fw_dir, "vbmeta_vendor.img")),
            ("init_boot", os.path.join(fw_dir, "init_boot.img")),
            ("boot", os.path.join(fw_dir, "boot.img")),
        ])
    return fix_parts


def build_flash_plan(
    pkg: RomPackage,
    options: FlashOptions,
    approved_lk: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Dựng danh sách bước flash hoàn chỉnh (hỗ trợ Xiaomi/Other và OPLUS).

    ``approved_lk``:
        - ``None``: giữ toàn bộ phân vùng LK chưa bị ``skip_lk`` loại (dùng để preview).
        - ``set[str]``: chỉ flash các phân vùng LK có tên (lowercase) trong tập này.
    """
    steps: list[dict[str, Any]] = []
    skipped_logs: list[str] = []
    approved_lk_lower = {k.lower() for k in approved_lk} if approved_lk is not None else None

    # Log trước các phân vùng bị Skip Preloader / Skip Modem / Skip LK
    seen_skipped: set[str] = set()
    for img in pkg.images:
        part = img.get("partition", "")
        pl = part.lower()
        if pl in seen_skipped:
            continue
        if is_skipped_by_options(part, options):
            seen_skipped.add(pl)
            if pl in PRELOADER_PARTITIONS:
                skipped_logs.append(tr("Skipped Preloader partition: {0}").format(part))
            elif pl in MODEM_PARTITIONS:
                skipped_logs.append(tr("Skipped Modem partition: {0}").format(part))
            else:
                skipped_logs.append(tr("Skipped LK partition: {0}").format(part))

    def _add_step(step: dict[str, Any], label: str | None = None) -> None:
        item = dict(step)
        item["display_label"] = label or step["name"]
        steps.append(item)

    _add_step({"name": tr("Set Active Slot A"), "type": "FASTBOOT", "args": ["set_active", "a"]})

    brand = (pkg.brand or "xiaomi").lower()
    fixes_checked = options.fix_fake_lock or options.fix_fastbootd
    selected_images, _ = filter_flash_images(pkg.images, options)

    def _should_skip_lk_runtime(part_name: str) -> bool:
        pl = part_name.lower()
        if pl not in LK_PARTITIONS:
            return False
        if options.skip_lk:
            skipped_logs.append(tr("Skipped LK partition: {0}").format(part_name))
            return True
        if approved_lk_lower is not None and pl not in approved_lk_lower:
            skipped_logs.append(tr("Skipped LK partition: {0}").format(part_name))
            return True
        return False

    if brand == "oplus":
        if fixes_checked:
            if options.fix_fake_lock:
                vboot_path = os.path.join(pkg.rom_dirs.get("images", ""), "vendorboot_stk.img")
                if os.path.exists(vboot_path):
                    _add_step({
                        "name": tr("Fix Fake Lock: Flash vendor_boot_a"),
                        "type": "FASTBOOT",
                        "args": ["flash", "vendor_boot_a", vboot_path],
                    })
                    _add_step({
                        "name": tr("Fix Fake Lock: Flash vendor_boot_b"),
                        "type": "FASTBOOT",
                        "args": ["flash", "vendor_boot_b", vboot_path],
                    })

            if options.fix_fastbootd:
                for part, p in _collect_fix_parts(pkg, options):
                    if os.path.exists(p):
                        _add_step({
                            "name": f"Fix FastbootD: Flash {part}",
                            "type": "FASTBOOT",
                            "args": ["flash", part, p],
                        })

            _add_step({
                "name": tr("Reboot to FastbootD"),
                "type": "FASTBOOT",
                "args": ["reboot", "fastboot"],
            })

        _add_step(
            {"name": tr("Initialize FastbootD"), "type": "SLEEP", "args": [10]},
            label=tr("Initialize FastbootD (10s)"),
        )
        _add_step({"name": tr("Delete leftover -cow partitions"), "type": "DELETE_COW", "args": []})

        fw_sys_images = [
            img for img in selected_images
            if img.get("folder_type") in ("firmware", "system")
            and img["partition"].lower() != "modem"
        ]
        for img in fw_sys_images:
            if _should_skip_lk_runtime(img["partition"]):
                continue
            for fs in build_flash_args(img["partition"], img["path"], brand, img.get("folder_type", "")):
                _add_step(fs)

        if options.erase_frp:
            _add_step({"name": tr("Erase FRP"), "type": "FASTBOOT", "args": ["erase", "frp"]})

        _add_step({"name": tr("Reboot to Bootloader"), "type": "FASTBOOT", "args": ["reboot", "bootloader"]})
        _add_step(
            {"name": tr("Initialize Bootloader"), "type": "SLEEP", "args": [5]},
            label=tr("Initialize Bootloader (5s)"),
        )

        modem_img = next((img for img in selected_images if img["partition"].lower() == "modem"), None)
        if modem_img:
            _add_step({"name": tr("Flash modem_a"), "type": "FASTBOOT", "args": ["flash", "modem_a", modem_img["path"]]})
            _add_step({"name": tr("Flash modem_b"), "type": "FASTBOOT", "args": ["flash", "modem_b", modem_img["path"]]})

        vendorboot_edt_path = os.path.join(pkg.rom_dirs.get("images", ""), "vendorboot_edt.img")
        if os.path.exists(vendorboot_edt_path):
            _add_step({
                "name": tr("Flash vendor_boot (EDT)"),
                "type": "FASTBOOT",
                "args": ["flash", "vendor_boot", vendorboot_edt_path],
            })
    else:
        if fixes_checked:
            if options.fix_fake_lock:
                vboot_path = os.path.join(pkg.rom_dirs.get("images", ""), "vendorboot_stk.img")
                if os.path.exists(vboot_path):
                    _add_step({
                        "name": tr("Fix Fake Lock: Flash vendor_boot"),
                        "type": "FASTBOOT",
                        "args": ["flash", "vendor_boot", vboot_path],
                    })
            if options.fix_fastbootd:
                for part, p in _collect_fix_parts(pkg, options):
                    if os.path.exists(p):
                        _add_step({
                            "name": f"Fix FastbootD: Flash {part}",
                            "type": "FASTBOOT",
                            "args": ["flash", part, p],
                        })

        for img in selected_images:
            if _should_skip_lk_runtime(img["partition"]):
                continue
            for fs in build_flash_args(img["partition"], img["path"], brand, img.get("folder_type", "")):
                _add_step(fs)
            if img["partition"].lower() == "super" and options.erase_frp:
                _add_step({"name": tr("Erase FRP"), "type": "FASTBOOT", "args": ["erase", "frp"]})

    if options.wipe_data:
        _add_step({"name": tr("Wipe Data (-w)"), "type": "FASTBOOT", "args": ["-w"]})

    _add_step({"name": tr("Set Active Slot A"), "type": "FASTBOOT", "args": ["set_active", "a"]})
    _add_step({
        "name": tr("Enable DM-Verity (CDMS)"),
        "type": "FASTBOOT",
        "args": ["oem", "cdms"],
        "ignore_failure": True,
    })

    if options.auto_reboot:
        _add_step(
            {"name": tr("Reboot"), "type": "FASTBOOT", "args": ["reboot"]},
            label=tr("Reboot System"),
        )

    return steps, skipped_logs
