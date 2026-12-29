from __future__ import annotations

import re
import shutil
from pathlib import Path

from .constants import DEFAULT_HEKATE_BOOTWAIT_SECONDS


def install_hekate_payload_aliases(output_dir: Path, downloaded_asset: Path) -> None:
    for relative_path in ("payload.bin", "atmosphere/reboot_payload.bin", "bootloader/update.bin"):
        target = output_dir / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(downloaded_asset, target)


def flatten_sdout_dir(output_dir: Path, downloaded_asset: Path) -> None:
    del downloaded_asset
    sdout_dir = output_dir / "SdOut"
    if not sdout_dir.exists():
        return

    for child in sdout_dir.iterdir():
        target = output_dir / child.name
        if child.is_dir():
            shutil.copytree(child, target, dirs_exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(child, target)

    shutil.rmtree(sdout_dir, ignore_errors=True)


def sanitize_hekate_ini(text: str) -> str:
    blocked_snippets = (
        "bootlogo_kefir.bmp",
        "switch.customfw.xyz",
        "vk.customfw.xyz",
        "vulpesvulpeos",
    )
    kept_lines = [line for line in text.splitlines() if not any(snippet in line for snippet in blocked_snippets)]
    return "\n".join(kept_lines).rstrip() + "\n"


def list_hekate_boot_entries(text: str) -> list[str]:
    entries: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section_name = stripped[1:-1].strip()
            if section_name.lower() != "config":
                entries.append(section_name)
    return entries


def find_hekate_boot_entry_index(text: str) -> int | None:
    entries = list_hekate_boot_entries(text)
    matchers = (
        lambda name: "atmosphere" in name.casefold() and "stock" not in name.casefold() and "emu" not in name.casefold() and "sys" in name.casefold(),
        lambda name: "atmosphere" in name.casefold() and "stock" not in name.casefold(),
        lambda name: name.casefold() == "full stock",
        lambda name: "stock" in name.casefold() and "emu" not in name.casefold(),
        lambda name: "sysnand" in name.casefold(),
        lambda name: "sys" in name.casefold() and "emu" not in name.casefold(),
    )
    for matcher in matchers:
        for index, name in enumerate(entries, start=1):
            if matcher(name):
                return index
    return None


def configure_hekate_ipl_autoboot_sysnand(text: str) -> str:
    sanitized = sanitize_hekate_ini(text)
    target_index = find_hekate_boot_entry_index(sanitized)
    if target_index is None:
        return sanitized

    lines = sanitized.splitlines()
    updated_lines: list[str] = []
    in_config = False
    current_entry_index = 0
    in_target_entry = False
    seen_autoboot = False
    seen_autoboot_list = False
    seen_bootwait = False
    seen_updater2p = False
    seen_emummc_force_disable = False

    def append_missing_config_keys() -> None:
        nonlocal seen_autoboot, seen_autoboot_list, seen_bootwait, seen_updater2p
        if not seen_autoboot:
            updated_lines.append(f"autoboot={target_index}")
            seen_autoboot = True
        if not seen_autoboot_list:
            updated_lines.append("autoboot_list=0")
            seen_autoboot_list = True
        if not seen_bootwait:
            updated_lines.append(f"bootwait={DEFAULT_HEKATE_BOOTWAIT_SECONDS}")
            seen_bootwait = True
        if not seen_updater2p:
            updated_lines.append("updater2p=1")
            seen_updater2p = True

    def append_missing_target_entry_keys() -> None:
        nonlocal seen_emummc_force_disable
        if in_target_entry and not seen_emummc_force_disable:
            updated_lines.append("emummc_force_disable=1")
            seen_emummc_force_disable = True

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            if in_config:
                append_missing_config_keys()
            append_missing_target_entry_keys()
            section_name = stripped[1:-1].strip().lower()
            in_config = section_name == "config"
            if not in_config:
                current_entry_index += 1
                in_target_entry = current_entry_index == target_index
                seen_emummc_force_disable = False
            else:
                in_target_entry = False
            updated_lines.append(line)
            continue

        if in_config:
            if re.match(r"^\s*autoboot\s*=", line):
                updated_lines.append(f"autoboot={target_index}")
                seen_autoboot = True
                continue
            if re.match(r"^\s*autoboot_list\s*=", line):
                updated_lines.append("autoboot_list=0")
                seen_autoboot_list = True
                continue
            if re.match(r"^\s*bootwait\s*=", line):
                updated_lines.append(f"bootwait={DEFAULT_HEKATE_BOOTWAIT_SECONDS}")
                seen_bootwait = True
                continue
            if re.match(r"^\s*updater2p\s*=", line):
                updated_lines.append("updater2p=1")
                seen_updater2p = True
                continue

        if in_target_entry and stripped.startswith("; [") and not seen_emummc_force_disable:
            updated_lines.append("emummc_force_disable=1")
            seen_emummc_force_disable = True

        if in_target_entry and re.match(r"^\s*emummc_force_disable\s*=", line):
            updated_lines.append("emummc_force_disable=1")
            seen_emummc_force_disable = True
            continue

        updated_lines.append(line)

    if in_config:
        append_missing_config_keys()
    append_missing_target_entry_keys()
    return "\n".join(updated_lines).rstrip() + "\n"


EMUIIBO_TITLE_ID = "0100000000000352"
SYS_CON_TITLE_ID = "690000000000000D"
SECONDARY_SYSMODULE_TITLE_IDS: tuple[str, ...] = (
    EMUIIBO_TITLE_ID,
    SYS_CON_TITLE_ID,
)


def disable_sysmodule_autoboot(output_dir: Path, title_id: str) -> None:
    boot2_flag = output_dir / "atmosphere" / "contents" / title_id / "flags" / "boot2.flag"
    if boot2_flag.is_file():
        boot2_flag.unlink()


def flatten_sdout_and_disable_emuiibo_autoboot(output_dir: Path, downloaded_asset: Path) -> None:
    flatten_sdout_dir(output_dir, downloaded_asset)
    disable_sysmodule_autoboot(output_dir, EMUIIBO_TITLE_ID)


def disable_sys_con_autoboot(output_dir: Path, downloaded_asset: Path) -> None:
    del downloaded_asset
    disable_sysmodule_autoboot(output_dir, SYS_CON_TITLE_ID)


POST_INSTALL_HOOKS = {
    "install_hekate_payload_aliases": install_hekate_payload_aliases,
    "flatten_sdout_dir": flatten_sdout_dir,
    "flatten_sdout_and_disable_emuiibo_autoboot": flatten_sdout_and_disable_emuiibo_autoboot,
    "disable_sys_con_autoboot": disable_sys_con_autoboot,
}

TEXT_TRANSFORMS = {
    "sanitize_hekate_ini": sanitize_hekate_ini,
    "configure_hekate_ipl_autoboot_sysnand": configure_hekate_ipl_autoboot_sysnand,
}


def run_post_install(name: str | None, output_dir: Path, downloaded_asset: Path) -> None:
    if not name:
        return
    POST_INSTALL_HOOKS[name](output_dir, downloaded_asset)


def apply_text_transform(name: str | None, text: str) -> str:
    if not name:
        return text
    return TEXT_TRANSFORMS[name](text)
