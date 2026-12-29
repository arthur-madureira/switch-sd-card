from __future__ import annotations

import json
from pathlib import Path

from .hooks import SECONDARY_SYSMODULE_TITLE_IDS

REQUIRED_PACK_FILES: tuple[str, ...] = (
    "payload.bin",
    "atmosphere/reboot_payload.bin",
    "bootloader/update.bin",
    "bootloader/hekate_ipl.ini",
    "atmosphere/config/system_settings.ini",
    "atmosphere/config/override_config.ini",
    "switch/.overlays/ovlmenu.ovl",
    "switch/aio-switch-updater/aio-switch-updater.nro",
    "config/aio-switch-updater/custom_packs.json",
    "kefir_like_manifest.txt",
)

FORBIDDEN_KEFIR_BRANDING: tuple[str, ...] = (
    "bootlogo_kefir.bmp",
    "switch.customfw.xyz",
    "vk.customfw.xyz",
    "vulpesvulpeos",
)

REQUIRED_SYSTEM_SETTINGS_SNIPPETS: tuple[str, ...] = (
    "dmnt_cheats_enabled_by_default = u8!0x0",
    "power_menu_reboot_function = str!payload",
    "usb30_force_enabled = u8!0x1",
)

REQUIRED_HEKATE_SNIPPETS: tuple[str, ...] = (
    "autoboot=1",
    "autoboot_list=0",
    "bootwait=3",
    "updater2p=1",
    "pkg3=atmosphere/package3",
    "emummc_force_disable=1",
)


def validate_built_pack(pack_dir: Path) -> None:
    errors: list[str] = []

    for rel_path in REQUIRED_PACK_FILES:
        file_path = pack_dir / rel_path
        if not file_path.is_file():
            errors.append(f"Arquivo obrigatorio ausente: {rel_path}")
        elif file_path.stat().st_size == 0:
            errors.append(f"Arquivo obrigatorio vazio: {rel_path}")

    payload_path = pack_dir / "payload.bin"
    reboot_payload_path = pack_dir / "atmosphere" / "reboot_payload.bin"
    if payload_path.is_file() and reboot_payload_path.is_file():
        if payload_path.read_bytes() != reboot_payload_path.read_bytes():
            errors.append("payload.bin difere de atmosphere/reboot_payload.bin")

    sys_settings_path = pack_dir / "atmosphere" / "config" / "system_settings.ini"
    if sys_settings_path.is_file():
        sys_settings = sys_settings_path.read_text(encoding="utf-8", errors="replace")
        for snippet in REQUIRED_SYSTEM_SETTINGS_SNIPPETS:
            if snippet not in sys_settings:
                errors.append(f"Configuracao esperada ausente em system_settings.ini: {snippet}")

    hekate_path = pack_dir / "bootloader" / "hekate_ipl.ini"
    if hekate_path.is_file():
        hekate_text = hekate_path.read_text(encoding="utf-8", errors="replace")
        for snippet in REQUIRED_HEKATE_SNIPPETS:
            if snippet not in hekate_text:
                errors.append(f"Configuracao esperada ausente em hekate_ipl.ini: {snippet}")
        for forbidden in FORBIDDEN_KEFIR_BRANDING:
            if forbidden in hekate_text:
                errors.append(f"Branding residual do Kefir encontrado em hekate_ipl.ini: {forbidden}")

    aio_cfg_path = pack_dir / "config" / "aio-switch-updater" / "custom_packs.json"
    if aio_cfg_path.is_file():
        try:
            aio_payload = json.loads(aio_cfg_path.read_text(encoding="utf-8"))
            ams_map = aio_payload.get("ams") if isinstance(aio_payload, dict) else None
            if not isinstance(ams_map, dict) or not ams_map:
                errors.append("config/aio-switch-updater/custom_packs.json nao define entradas em 'ams'")
        except json.JSONDecodeError as exc:
            errors.append(f"JSON invalido em config/aio-switch-updater/custom_packs.json: {exc}")

    for title_id in SECONDARY_SYSMODULE_TITLE_IDS:
        boot2_flag = pack_dir / "atmosphere" / "contents" / title_id / "flags" / "boot2.flag"
        if boot2_flag.exists():
            errors.append(
                f"Sysmodule secundario ({title_id}) ainda possui flags/boot2.flag ativo no boot"
            )

    if errors:
        formatted = "\n".join(f"- {error}" for error in errors)
        raise RuntimeError(f"Smoke test do pack falhou:\n{formatted}")
