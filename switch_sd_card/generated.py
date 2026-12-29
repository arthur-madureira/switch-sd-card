from __future__ import annotations

import json
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import date
from hashlib import sha1
from pathlib import Path
from typing import Any

from .constants import AMIIBOAPI_FALLBACK_URL, AMIIBOAPI_URL, USER_AGENT
from .fs_utils import sanitize_path_fragment
from .models import AssetSpec, InstalledItem


@dataclass(frozen=True)
class AmiiboCatalogEntry:
    id_hex: str
    name: str
    series_name: str
    amiibo_id: dict[str, int]


def reverse_ushort(value: int) -> int:
    return ((value & 0xFF) << 8) | ((value >> 8) & 0xFF)


def parse_amiibo_id(id_hex: str) -> dict[str, int]:
    normalized = id_hex.lower().removeprefix("0x")
    if len(normalized) != 16:
        raise RuntimeError(f"ID de amiibo invalido: {id_hex}")

    return {
        "game_character_id": reverse_ushort(int(normalized[0:4], 16)),
        "character_variant": int(normalized[4:6], 16),
        "figure_type": int(normalized[6:8], 16),
        "model_number": int(normalized[8:12], 16),
        "series": int(normalized[12:14], 16),
    }


def parse_amiiboapi_payload(payload: dict[str, Any]) -> list[AmiiboCatalogEntry]:
    if "amiibo" in payload:
        entries = []
        for item in payload["amiibo"]:
            id_hex = f"{item['head']}{item['tail']}"
            entries.append(
                AmiiboCatalogEntry(
                    id_hex=id_hex.lower(),
                    name=str(item["name"]),
                    series_name=str(item["amiiboSeries"]),
                    amiibo_id=parse_amiibo_id(id_hex),
                )
            )
        return sorted(entries, key=lambda entry: (entry.series_name.casefold(), entry.name.casefold(), entry.id_hex))

    if "amiibos" in payload:
        series_lookup = payload.get("amiibo_series", {})
        entries = []
        for id_hex, item in payload["amiibos"].items():
            amiibo_id = parse_amiibo_id(id_hex)
            series_key = f"0x{amiibo_id['series']:02x}"
            entries.append(
                AmiiboCatalogEntry(
                    id_hex=id_hex.lower().removeprefix("0x"),
                    name=str(item["name"]),
                    series_name=str(series_lookup.get(series_key, "Unknown")),
                    amiibo_id=amiibo_id,
                )
            )
        return sorted(entries, key=lambda entry: (entry.series_name.casefold(), entry.name.casefold(), entry.id_hex))

    raise RuntimeError("Formato de payload do AmiiboAPI nao reconhecido.")


def normalize_ascii_name(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    return sanitize_path_fragment(ascii_text).strip() or "amiibo"


def build_amiibo_directory_name(entry: AmiiboCatalogEntry) -> str:
    return f"{normalize_ascii_name(entry.name)} [{entry.id_hex.upper()}]"


def build_amiibo_series_directory_name(entry: AmiiboCatalogEntry) -> str:
    return normalize_ascii_name(entry.series_name)


def build_amiibo_uuid(entry: AmiiboCatalogEntry) -> list[int]:
    digest = sha1(entry.id_hex.encode("ascii")).digest()
    return list(digest[:7]) + [0, 0, 0]


def build_amiibo_json(entry: AmiiboCatalogEntry, current_date: date) -> dict[str, Any]:
    date_json = {"y": current_date.year, "m": current_date.month, "d": current_date.day}
    return {
        "first_write_date": date_json,
        "id": entry.amiibo_id,
        "last_write_date": date_json,
        "mii_charinfo_file": "mii-charinfo.bin",
        "name": entry.name,
        "uuid": build_amiibo_uuid(entry),
        "use_random_uuid": False,
        "version": 0,
        "write_counter": 0,
    }


def build_amiibo_areas_json() -> dict[str, Any]:
    return {
        "areas": [],
        "current_area_access_id": 0,
    }


def write_emuiibo_catalog(output_dir: Path, entries: list[AmiiboCatalogEntry], current_date: date | None = None) -> int:
    current_date = current_date or date.today()
    base_dir = output_dir / "emuiibo" / "amiibo"
    base_dir.mkdir(parents=True, exist_ok=True)

    for entry in entries:
        amiibo_dir = base_dir / build_amiibo_series_directory_name(entry) / build_amiibo_directory_name(entry)
        amiibo_dir.mkdir(parents=True, exist_ok=True)
        (amiibo_dir / "amiibo.flag").touch()
        (amiibo_dir / "amiibo.json").write_text(
            json.dumps(build_amiibo_json(entry, current_date), ensure_ascii=False, indent=4),
            encoding="utf-8",
        )
        (amiibo_dir / "areas.json").write_text(
            json.dumps(build_amiibo_areas_json(), ensure_ascii=False, indent=4),
            encoding="utf-8",
        )

    return len(entries)


def fetch_amiiboapi_payload(downloads_dir: Path) -> tuple[dict[str, Any], str, Path]:
    target_path = downloads_dir / "amiiboapi.json"
    target_path.parent.mkdir(parents=True, exist_ok=True)
    last_error: Exception | None = None

    for source_url in (AMIIBOAPI_URL, AMIIBOAPI_FALLBACK_URL):
        request = urllib.request.Request(source_url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=15) as response:
                raw_payload = response.read()
            payload = json.loads(raw_payload.decode("utf-8"))
            target_path.write_bytes(raw_payload)
            return payload, source_url, target_path
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc

    raise RuntimeError(f"Nao consegui obter a lista de amiibos da API. Ultimo erro: {last_error}")


def generate_amiiboapi_emuiibo_full_set(
    output_dir: Path,
    downloads_dir: Path,
    spec: AssetSpec,
) -> InstalledItem:
    payload, source_url, asset_path = fetch_amiiboapi_payload(downloads_dir)
    entries = parse_amiiboapi_payload(payload)
    written_count = write_emuiibo_catalog(output_dir, entries)
    tag = f"{written_count}-entries"
    return InstalledItem(
        name=spec.display_name,
        repo=spec.repo,
        tag=tag,
        asset_name=asset_path.name,
        download_url=source_url,
    )


ATMOSPHERE_SYSTEM_SETTINGS_INI = """[atmosphere]
dmnt_cheats_enabled_by_default = u8!0x0
dmnt_always_save_cheat_toggles = u8!0x1
fatal_auto_reboot_interval = u64!5000
power_menu_reboot_function = str!payload

[olsc]
enable_olsc_communication_block = u8!0x1

[usb]
usb30_force_enabled = u8!0x1
"""

ATMOSPHERE_OVERRIDE_CONFIG_INI = """[hbl_config]
; Album (010000000000100D): abrir normalmente abre o Album (sem modo applet).
; Segurar R ao abrir o Album ainda abre o hbmenu em modo applet se necessario.
program_id_0=010000000000100D
override_address_space=39_bit
override_key_0=R

; Segurar R ao abrir qualquer jogo/aplicativo abre o hbmenu em modo completo (Full RAM, sem modo applet).
override_any_app=true
override_any_app_key=R
override_any_app_address_space=39_bit
path=atmosphere/hbl.nsp

[default_config]
override_key=!L
cheat_enable_key=L
"""


def generate_atmosphere_tuned_configs(
    output_dir: Path,
    downloads_dir: Path,
    spec: AssetSpec,
) -> InstalledItem:
    del downloads_dir
    config_dir = output_dir / "atmosphere" / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "system_settings.ini").write_text(ATMOSPHERE_SYSTEM_SETTINGS_INI, encoding="utf-8")
    (config_dir / "override_config.ini").write_text(ATMOSPHERE_OVERRIDE_CONFIG_INI, encoding="utf-8")
    return InstalledItem(
        name=spec.display_name,
        repo=spec.repo,
        tag="built-in",
        asset_name="system_settings.ini + override_config.ini",
        download_url="local://atmosphere_tuned_configs",
    )


GENERATED_COMPONENTS = {
    "amiiboapi_emuiibo_full_set": generate_amiiboapi_emuiibo_full_set,
    "atmosphere_tuned_configs": generate_atmosphere_tuned_configs,
}


def install_generated_component(
    output_dir: Path,
    downloads_dir: Path,
    spec: AssetSpec,
) -> InstalledItem:
    if not spec.generator:
        raise RuntimeError(f"Componente '{spec.display_name}' nao define gerador.")
    return GENERATED_COMPONENTS[spec.generator](output_dir, downloads_dir, spec)
