from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Any

from .aio_export import create_zip, write_custom_packs_template
from .builder import apply_release_overrides, build_pack
from .catalog import SUPPORTED_COMPONENTS
from .constants import ATMOSPHERE_REPO, DEFAULT_HEKATE_BOOTWAIT_SECONDS, DEFAULT_KEFIR_REF, kefir_archive_url
from .fs_utils import sanitize_path_fragment
from .generated import (
    ATMOSPHERE_OVERRIDE_CONFIG_INI,
    ATMOSPHERE_SYSTEM_SETTINGS_INI,
    HEKATE_IPL_INI,
    build_aio_custom_packs_payload,
)
from .hooks import SECONDARY_SYSMODULE_TITLE_IDS
from .http import UpstreamClient, pick_asset
from .models import AssetSpec, BuildOptions, InstalledItem
from .validator import validate_built_pack


@dataclass(frozen=True)
class PackProfile:
    id: str
    release_tag: str
    title: str
    atmosphere_version: str
    kefir_ref: str
    zip_name: str
    aio_display_name: str
    hos_supported: str = ""
    compatibility_notes: tuple[str, ...] = ()


def load_profiles(profiles_path: Path) -> list[PackProfile]:
    raw = json.loads(profiles_path.read_text(encoding="utf-8"))
    entries = raw.get("profiles")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError(f"Arquivo de perfis invalido ou vazio: {profiles_path}")

    profiles: list[PackProfile] = []
    for entry in entries:
        notes_raw = entry.get("compatibility_notes") or []
        profiles.append(
            PackProfile(
                id=str(entry["id"]).strip(),
                release_tag=str(entry["release_tag"]).strip(),
                title=str(entry["title"]).strip(),
                atmosphere_version=str(entry.get("atmosphere_version") or "").strip(),
                kefir_ref=str(entry.get("kefir_ref") or DEFAULT_KEFIR_REF).strip(),
                zip_name=str(entry["zip_name"]).strip(),
                aio_display_name=str(entry["aio_display_name"]).strip(),
                hos_supported=str(entry.get("hos_supported") or "").strip(),
                compatibility_notes=tuple(str(note).strip() for note in notes_raw if str(note).strip()),
            )
        )
    return profiles


def get_profile(profiles_path: Path, profile_id: str) -> PackProfile:
    for profile in load_profiles(profiles_path):
        if profile.id == profile_id:
            return profile
    raise RuntimeError(f"Perfil '{profile_id}' nao encontrado em {profiles_path}.")


def build_release_overrides(profile: PackProfile) -> dict[str, str]:
    overrides: dict[str, str] = {}
    if profile.atmosphere_version:
        overrides[ATMOSPHERE_REPO] = profile.atmosphere_version
    return overrides


def parse_semver_tuple(version_str: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", version_str)
    return tuple(int(n) for n in nums)


def _pick_max_version(candidates: list[str]) -> str | None:
    if not candidates:
        return None
    return max(candidates, key=parse_semver_tuple)


def extract_max_hos_from_atmosphere_notes(body: str) -> str | None:
    matches = re.findall(
        r"(?:basic\s+)?support\s+was\s+added\s+for\s+(\d+\.\d+\.\d+)",
        body or "",
        flags=re.IGNORECASE,
    )
    return _pick_max_version(matches)


def extract_max_hos_from_hekate_notes(body: str) -> str | None:
    explicit = re.findall(
        r"Latest\s+HOS\s+supported:\s*(\d+\.\d+\.\d+)",
        body or "",
        flags=re.IGNORECASE,
    )
    if explicit:
        return _pick_max_version(explicit)
    fallback = re.findall(
        r"HOS\s+(\d+\.\d+\.\d+)\s+support",
        body or "",
        flags=re.IGNORECASE,
    )
    return _pick_max_version(fallback)


def extract_max_hos_from_mission_control_notes(body: str) -> str | None:
    matches = re.findall(
        r"support\s+for\s+firmware\s+(\d+\.\d+\.\d+)",
        body or "",
        flags=re.IGNORECASE,
    )
    return _pick_max_version(matches)


def extract_atmosphere_bundled_versions(asset_name: str) -> tuple[str | None, str | None]:
    hbl_match = re.search(r"\+hbl-([0-9]+(?:\.[0-9]+)*)", asset_name or "")
    hbmenu_match = re.search(r"\+hbmenu-([0-9]+(?:\.[0-9]+)*)", asset_name or "")
    return (
        hbl_match.group(1) if hbl_match else None,
        hbmenu_match.group(1) if hbmenu_match else None,
    )


def extract_nyx_version(asset_name: str) -> str | None:
    match = re.search(r"_Nyx_([0-9]+(?:\.[0-9]+)*)", asset_name or "")
    return match.group(1) if match else None


def resolve_component_versions(
    specs: tuple[AssetSpec, ...] | list[AssetSpec],
    profile: PackProfile,
    client: UpstreamClient,
) -> tuple[list[dict[str, str]], dict[str, dict[str, Any]]]:
    effective_specs = apply_release_overrides(list(specs), build_release_overrides(profile))
    resolved: list[dict[str, str]] = []
    release_metadata: dict[str, dict[str, Any]] = {}

    for spec in effective_specs:
        if spec.generator is not None:
            builtin_generators = {
                "atmosphere_tuned_configs": ("system_settings.ini + override_config.ini", "local://atmosphere_tuned_configs"),
                "hekate_ipl_config": ("bootloader/hekate_ipl.ini", "local://hekate_ipl_config"),
                "aio_custom_packs_config": ("config/aio-switch-updater/custom_packs.json", "local://aio_custom_packs_config"),
            }
            if spec.generator in builtin_generators:
                asset_name, download_url = builtin_generators[spec.generator]
                resolved.append(
                    {
                        "name": spec.display_name,
                        "repo": spec.repo,
                        "tag": "built-in",
                        "asset_name": asset_name,
                        "download_url": download_url,
                    }
                )
                continue
            resolved.append(
                {
                    "name": spec.display_name,
                    "repo": spec.repo,
                    "tag": "dynamic",
                    "asset_name": "amiiboapi.json",
                    "download_url": "",
                }
            )
            continue

        if spec.repo_copy_specs:
            target_ref = spec.release_tag or profile.kefir_ref
            target_fragment = sanitize_path_fragment(target_ref)
            commit_sha = client.resolve_git_commit_sha(spec.repo, target_ref)
            resolved.append(
                {
                    "name": spec.display_name,
                    "repo": spec.repo,
                    "tag": target_ref,
                    "commit_sha": commit_sha,
                    "asset_name": f"kefir-{target_fragment}.zip",
                    "download_url": kefir_archive_url(target_ref),
                }
            )
            continue

        release = client.resolve_release(spec)
        asset = pick_asset(release, spec)
        release_metadata[spec.repo] = release
        resolved.append(
            {
                "name": spec.display_name,
                "repo": spec.repo,
                "tag": str(release["tag_name"]),
                "asset_name": str(asset["name"]),
                "download_url": str(asset["browser_download_url"]),
            }
        )

    return resolved, release_metadata


def _find_item_by_repo(
    installed_items: list[InstalledItem],
    repo: str,
    asset_suffix: str | None = None,
) -> InstalledItem | None:
    for item in installed_items:
        if item.repo != repo:
            continue
        if asset_suffix and not item.asset_name.endswith(asset_suffix):
            continue
        return item
    return None


def build_compatibility_info(
    profile: PackProfile,
    release_metadata: dict[str, dict[str, Any]],
    installed_items: list[InstalledItem],
) -> dict[str, Any]:
    ams_item = _find_item_by_repo(installed_items, ATMOSPHERE_REPO, ".zip")
    hekate_item = _find_item_by_repo(installed_items, "CTCaer/hekate", ".zip")
    mc_item = _find_item_by_repo(installed_items, "ndeadly/MissionControl", ".zip")
    sp_item = _find_item_by_repo(installed_items, "impeeza/sys-patch")
    uh_item = _find_item_by_repo(installed_items, "ppkantorski/Ultrahand-Overlay")
    nxl_item = _find_item_by_repo(installed_items, "ppkantorski/nx-ovlloader")
    ovlsys_item = _find_item_by_repo(installed_items, "ppkantorski/ovl-sysmodules")
    dbi_item = _find_item_by_repo(installed_items, "rashevskyv/DBIPatcher", "DBI.nro")
    sphaira_item = _find_item_by_repo(installed_items, "ITotalJustice/sphaira")
    syscon_item = _find_item_by_repo(installed_items, "o0Zz/sys-con")
    nxal_item = _find_item_by_repo(installed_items, "aoihera/NX-Activity-Log")

    ams_body = str((release_metadata.get(ATMOSPHERE_REPO) or {}).get("body") or "")
    hekate_body = str((release_metadata.get("CTCaer/hekate") or {}).get("body") or "")
    mc_body = str((release_metadata.get("ndeadly/MissionControl") or {}).get("body") or "")

    atmosphere_hos = extract_max_hos_from_atmosphere_notes(ams_body)
    hekate_hos = extract_max_hos_from_hekate_notes(hekate_body)
    mission_control_hos = extract_max_hos_from_mission_control_notes(mc_body)

    hbl_version, hbmenu_version = extract_atmosphere_bundled_versions(ams_item.asset_name if ams_item else "")
    nyx_version = extract_nyx_version(hekate_item.asset_name if hekate_item else "")

    hos_supported = atmosphere_hos or profile.hos_supported or "desconhecido"
    alignment_warnings: list[str] = []
    target_tuple = parse_semver_tuple(hos_supported) if hos_supported != "desconhecido" else ()

    if target_tuple and hekate_hos and parse_semver_tuple(hekate_hos) < target_tuple:
        alignment_warnings.append(
            f"hekate ({hekate_item.tag if hekate_item else '?'}) indica suporte HOS ate {hekate_hos}, abaixo de {hos_supported}."
        )
    if target_tuple and mission_control_hos and parse_semver_tuple(mission_control_hos) < target_tuple:
        alignment_warnings.append(
            f"Mission Control ({mc_item.tag if mc_item else '?'}) indica suporte HOS ate {mission_control_hos}, abaixo de {hos_supported}."
        )

    return {
        "hos_supported": hos_supported,
        "atmosphere_version": ams_item.tag if ams_item else profile.atmosphere_version or "unknown",
        "atmosphere_hos": atmosphere_hos,
        "hbl_version": hbl_version,
        "hbmenu_version": hbmenu_version,
        "hekate_version": hekate_item.tag if hekate_item else None,
        "nyx_version": nyx_version,
        "hekate_hos": hekate_hos,
        "mission_control_version": mc_item.tag if mc_item else None,
        "mission_control_hos": mission_control_hos,
        "sys_patch_version": sp_item.tag if sp_item else None,
        "ultrahand_version": uh_item.tag if uh_item else None,
        "nx_ovlloader_version": nxl_item.tag if nxl_item else None,
        "ovl_sysmodules_version": ovlsys_item.tag if ovlsys_item else None,
        "dbi_version": dbi_item.tag if dbi_item else None,
        "sphaira_version": sphaira_item.tag if sphaira_item else None,
        "sys_con_version": syscon_item.tag if syscon_item else None,
        "nx_activity_log_version": nxal_item.tag if nxal_item else None,
        "kefir_ref": profile.kefir_ref,
        "alignment_warnings": alignment_warnings,
        "notes": list(profile.compatibility_notes),
    }


def build_dynamic_release_title(profile: PackProfile, compatibility: dict[str, Any]) -> str:
    hos = compatibility.get("hos_supported")
    ams = compatibility.get("atmosphere_version")
    hekate = compatibility.get("hekate_version")
    if hos and hos != "desconhecido" and ams and hekate:
        return f"Switch SD Pack — HOS ate {hos} (AMS {ams} / hekate {hekate})"
    return profile.title


def detect_critical_hos_mismatch(
    profile: PackProfile,
    release_metadata: dict[str, dict[str, Any]],
) -> str | None:
    ams_body = str((release_metadata.get(ATMOSPHERE_REPO) or {}).get("body") or "")
    hekate_body = str((release_metadata.get("CTCaer/hekate") or {}).get("body") or "")

    atmosphere_hos = extract_max_hos_from_atmosphere_notes(ams_body) or profile.hos_supported
    hekate_hos = extract_max_hos_from_hekate_notes(hekate_body)
    if not atmosphere_hos or not hekate_hos:
        return None
    if parse_semver_tuple(hekate_hos) < parse_semver_tuple(atmosphere_hos):
        return (
            f"hekate indica suporte HOS ate {hekate_hos}, abaixo do Atmosphere ({atmosphere_hos})"
        )
    return None


def compute_versions_fingerprint(
    profile: PackProfile,
    resolved_items: list[dict[str, str]],
) -> str:
    canonical = {
        "kefir_ref": profile.kefir_ref,
        "atmosphere_version": profile.atmosphere_version,
        "builtin_configs": {
            "atmosphere_system_settings": ATMOSPHERE_SYSTEM_SETTINGS_INI,
            "atmosphere_override_config": ATMOSPHERE_OVERRIDE_CONFIG_INI,
            "hekate_ipl": HEKATE_IPL_INI,
            "hekate_bootwait": DEFAULT_HEKATE_BOOTWAIT_SECONDS,
            "hekate_updater2p": 1,
            "aio_custom_packs": build_aio_custom_packs_payload(),
            "disabled_secondary_sysmodules": list(SECONDARY_SYSMODULE_TITLE_IDS),
        },
        "items": sorted(
            (
                {
                    "name": item.get("name", ""),
                    "repo": item.get("repo", ""),
                    "tag": item.get("tag", ""),
                    "commit_sha": item.get("commit_sha", ""),
                    "asset_name": item.get("asset_name", ""),
                    "download_url": item.get("download_url", ""),
                }
                for item in resolved_items
            ),
            key=lambda row: (row["repo"], row["name"], row["asset_name"]),
        ),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def load_previous_versions(previous_versions_path: Path | None) -> dict[str, Any] | None:
    if previous_versions_path is None or not previous_versions_path.is_file():
        return None
    try:
        payload = json.loads(previous_versions_path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def compute_component_changes(
    previous_items: list[dict[str, Any]] | None,
    current_items: list[InstalledItem],
) -> list[dict[str, str]]:
    if not previous_items:
        return []

    prev_map = {
        (str(item.get("repo", "")), str(item.get("name", ""))): str(item.get("tag", ""))
        for item in previous_items
    }
    curr_map = {
        (item.repo, item.name): item.tag
        for item in current_items
    }

    changes: list[dict[str, str]] = []
    for key in sorted(set(prev_map) | set(curr_map)):
        repo, name = key
        old_tag = prev_map.get(key)
        new_tag = curr_map.get(key)
        if old_tag is None and new_tag is not None:
            changes.append({"status": "added", "name": name, "repo": repo, "old_tag": "", "new_tag": new_tag})
        elif new_tag is None and old_tag is not None:
            changes.append({"status": "removed", "name": name, "repo": repo, "old_tag": old_tag, "new_tag": ""})
        elif old_tag != new_tag:
            changes.append(
                {
                    "status": "updated",
                    "name": name,
                    "repo": repo,
                    "old_tag": old_tag or "",
                    "new_tag": new_tag or "",
                }
            )
    return changes


def render_release_notes(
    profile: PackProfile,
    repo: str,
    installed_items: list[InstalledItem],
    built_at_utc: str,
    file_count: int,
    zip_size_bytes: int,
    compatibility: dict[str, Any] | None = None,
    changes: list[dict[str, str]] | None = None,
    had_previous_release: bool = False,
) -> str:
    direct_url = f"https://github.com/{repo}/releases/download/{profile.release_tag}/{profile.zip_name}"
    aio_url = f"https://github.com/{repo}/releases/download/{profile.release_tag}/aio-switch-updater-custom_packs.json"
    checksums_url = f"https://github.com/{repo}/releases/download/{profile.release_tag}/SHA256SUMS.txt"
    zip_mb = zip_size_bytes / (1024 * 1024)
    title = build_dynamic_release_title(profile, compatibility) if compatibility else profile.title

    lines = [
        f"## {title}",
        "",
        f"- **Perfil:** `{profile.id}`",
        f"- **Gerado em (UTC):** `{built_at_utc}`",
        f"- **Arquivos no ZIP:** `{file_count}` ({zip_mb:.1f} MB)",
        f"- **Download direto:** `{profile.zip_name}` ({direct_url})",
        f"- **AIO-Switch-Updater:** `aio-switch-updater-custom_packs.json` ({aio_url})",
        f"- **Checksums SHA-256:** `SHA256SUMS.txt` ({checksums_url})",
        "",
    ]

    if compatibility:
        hos_supported = compatibility.get("hos_supported") or "desconhecido"
        ams_ver = compatibility.get("atmosphere_version") or "?"
        ams_hos = compatibility.get("atmosphere_hos") or hos_supported
        hbl_ver = compatibility.get("hbl_version") or "?"
        hbmenu_ver = compatibility.get("hbmenu_version") or "?"
        hekate_ver = compatibility.get("hekate_version") or "?"
        nyx_ver = compatibility.get("nyx_version") or "?"
        hekate_hos = compatibility.get("hekate_hos") or "?"
        mc_ver = compatibility.get("mission_control_version") or "?"
        mc_hos = compatibility.get("mission_control_hos") or "?"
        sp_ver = compatibility.get("sys_patch_version") or "?"
        uh_ver = compatibility.get("ultrahand_version") or "?"
        nxl_ver = compatibility.get("nx_ovlloader_version") or "?"
        ovlsys_ver = compatibility.get("ovl_sysmodules_version") or "?"
        dbi_ver = compatibility.get("dbi_version") or "?"
        sphaira_ver = compatibility.get("sphaira_version") or "?"
        syscon_ver = compatibility.get("sys_con_version") or "?"
        nxal_ver = compatibility.get("nx_activity_log_version") or "?"
        warnings = compatibility.get("alignment_warnings") or []
        notes = compatibility.get("notes") or []

        lines.extend(
            [
                "### Compatibilidade",
                "",
                "| Item | Detalhes |",
                "| --- | --- |",
                f"| **Firmware (HOS) suportado** | ate **`{hos_supported}`** |",
                f"| **Atmosphere** | `{ams_ver}` (`hbl {hbl_ver}`, `hbmenu {hbmenu_ver}`) — suporte HOS ate `{ams_hos}` |",
                f"| **Bootloader** | `hekate {hekate_ver}` + `Nyx {nyx_ver}` — suporte HOS ate `{hekate_hos}` (`payload.bin` na raiz + `hekate_ipl.ini` proprio com `pkg3`, autoboot 3s e `updater2p=1`) |",
                f"| **Mission Control** | `{mc_ver}` — suporte HOS ate `{mc_hos}` |",
                f"| **Patches / Overlays / Apps** | `sys-patch {sp_ver}`, `Ultrahand {uh_ver}`, `ppkantorski/nx-ovlloader {nxl_ver}`, `ppkantorski/ovl-sysmodules {ovlsys_ver}`, `DBI {dbi_ver}` (PT-BR ativo + EN), `Sphaira {sphaira_ver}`, `NX-Activity-Log {nxal_ver}`, `sys-con {syscon_ver}` |",
                "| **Configs e exefs_patches** | `system_settings.ini` (USB 3.0 forcado, cheats off/save, reboot para payload/Hekate, auto-reboot 5s, bloqueio OLSC), `override_config.ini` (Album normal; `R` + jogo/app abre hbmenu em Full RAM) + 8 pastas `exefs_patches` do Kefir (`nfim_ctest`, `SaltyNX_Fixes`, etc.) |",
                f"| **Referencia Kefir** | tag `{compatibility.get('kefir_ref')}` (configs neutras e Linkalho) + `master` (pacote/config Ultrahand e 8 `exefs_patches`) |",
                "",
            ]
        )
        if warnings:
            lines.append("> **Avisos de alinhamento:**")
            for warning in warnings:
                lines.append(f"> - {warning}")
            lines.append("")
        else:
            lines.append(f"> Todos os componentes criticos alinhados para **HOS ate `{hos_supported}`**.")
            lines.append("")

        if notes:
            for note in notes:
                lines.append(f"- {note}")
            lines.append("")

    if changes:
        lines.extend(["### Alteracoes desde a release anterior", ""])
        for change in changes:
            status = change["status"]
            if status == "updated":
                lines.append(f"- **Atualizado:** {change['name']} (`{change['old_tag']}` -> `{change['new_tag']}`)")
            elif status == "added":
                lines.append(f"- **Adicionado:** {change['name']} (`{change['new_tag']}`)")
            elif status == "removed":
                lines.append(f"- **Removido:** {change['name']} (`{change['old_tag']}`)")
        lines.append("")
    elif had_previous_release:
        lines.extend(
            [
                "### Alteracoes desde a release anterior",
                "",
                "- Rebuild forcado ou metadados atualizados (sem alteracoes de versao nos componentes).",
                "",
            ]
        )

    lines.extend(
        [
            "### Componentes incluidos",
            "",
            "| Componente | Origem | Versao / Tag | Asset |",
            "| --- | --- | --- | --- |",
        ]
    )
    for item in installed_items:
        lines.append(f"| {item.name} | `{item.repo}` | `{item.tag}` | `{item.asset_name}` |")

    lines.extend(
        [
            "",
            "Extraia o conteudo do ZIP diretamente na raiz do cartao microSD.",
        ]
    )
    return "\n".join(lines) + "\n"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_sha256sums(output_dir: Path, artifact_paths: list[Path]) -> Path:
    checksums_path = output_dir / "SHA256SUMS.txt"
    lines = [
        f"{sha256_file(path)}  {path.name}"
        for path in sorted(artifact_paths, key=lambda item: item.name)
    ]
    checksums_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return checksums_path


def write_github_output(output_path: Path | None, values: dict[str, str]) -> None:
    if output_path is None:
        return
    with output_path.open("a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}={value}\n")


def run_ci_release(
    profile: PackProfile,
    repo: str,
    output_dir: Path,
    previous_versions_file: Path | None = None,
    force: bool = False,
    block_misaligned: bool = False,
    github_output: Path | None = None,
    client: UpstreamClient | None = None,
) -> dict[str, Any]:
    client = client or UpstreamClient()
    resolved_items, release_metadata = resolve_component_versions(SUPPORTED_COMPONENTS, profile, client)
    fingerprint = compute_versions_fingerprint(profile, resolved_items)
    previous_payload = load_previous_versions(previous_versions_file)
    previous_fp = str(previous_payload.get("fingerprint")) if previous_payload and previous_payload.get("fingerprint") else None

    if previous_fp == fingerprint and not force:
        print(f"Nenhuma atualizacao upstream detectada para {profile.id}.")
        result_outputs = {
            "changed": "false",
            "blocked": "false",
            "release_tag": profile.release_tag,
            "release_title": profile.title,
            "fingerprint": fingerprint,
        }
        write_github_output(github_output, result_outputs)
        return result_outputs

    if block_misaligned and not force:
        mismatch_reason = detect_critical_hos_mismatch(profile, release_metadata)
        if mismatch_reason is not None:
            print(
                f"Publicacao adiada para {profile.id}: {mismatch_reason}. "
                "Use --force para publicar mesmo assim."
            )
            result_outputs = {
                "changed": "false",
                "blocked": "true",
                "blocked_reason": mismatch_reason,
                "release_tag": profile.release_tag,
                "release_title": profile.title,
                "fingerprint": fingerprint,
            }
            write_github_output(github_output, result_outputs)
            return result_outputs

    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    pack_dir = output_dir / "pack"

    build_result = build_pack(
        BuildOptions(
            output_dir=pack_dir,
            keep_downloads=False,
            apply_safe_configs=True,
            release_overrides=build_release_overrides(profile),
            kefir_ref=profile.kefir_ref,
        ),
        list(SUPPORTED_COMPONENTS),
        client=client,
        log=print,
    )

    validate_built_pack(pack_dir)

    compatibility = build_compatibility_info(profile, release_metadata, build_result.installed_items)
    release_title = build_dynamic_release_title(profile, compatibility)
    previous_items = previous_payload.get("items") if previous_payload else None
    changes = compute_component_changes(previous_items, build_result.installed_items)

    zip_path = output_dir / profile.zip_name
    file_count, _total_uncompressed = create_zip(pack_dir, zip_path)
    zip_size_bytes = zip_path.stat().st_size

    direct_url = f"https://github.com/{repo}/releases/download/{profile.release_tag}/{profile.zip_name}"
    aio_json_path = write_custom_packs_template(output_dir, profile.aio_display_name, direct_url)

    manifest_src = pack_dir / "kefir_like_manifest.txt"
    manifest_dst = output_dir / "kefir_like_manifest.txt"
    shutil.copy2(manifest_src, manifest_dst)

    built_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    versions_path = output_dir / "versions.json"
    versions_payload = {
        "profile_id": profile.id,
        "release_tag": profile.release_tag,
        "title": release_title,
        "atmosphere_version": profile.atmosphere_version or "latest",
        "kefir_ref": profile.kefir_ref,
        "built_at_utc": built_at_utc,
        "fingerprint": fingerprint,
        "compatibility": compatibility,
        "items": [
            {
                "name": item.name,
                "repo": item.repo,
                "tag": item.tag,
                "asset_name": item.asset_name,
                "download_url": item.download_url,
            }
            for item in build_result.installed_items
        ],
    }
    versions_path.write_text(json.dumps(versions_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    checksums_path = write_sha256sums(
        output_dir,
        [zip_path, manifest_dst, aio_json_path, versions_path],
    )

    notes_path = output_dir / "release_notes.md"
    notes_path.write_text(
        render_release_notes(
            profile=profile,
            repo=repo,
            installed_items=build_result.installed_items,
            built_at_utc=built_at_utc,
            file_count=file_count,
            zip_size_bytes=zip_size_bytes,
            compatibility=compatibility,
            changes=changes,
            had_previous_release=previous_payload is not None,
        ),
        encoding="utf-8",
    )

    shutil.rmtree(pack_dir, ignore_errors=True)

    result_outputs = {
        "changed": "true",
        "blocked": "false",
        "release_tag": profile.release_tag,
        "release_title": release_title,
        "fingerprint": fingerprint,
        "zip_path": str(zip_path),
        "manifest_path": str(manifest_dst),
        "aio_json_path": str(aio_json_path),
        "versions_path": str(versions_path),
        "checksums_path": str(checksums_path),
        "notes_path": str(notes_path),
    }
    write_github_output(github_output, result_outputs)
    return result_outputs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Resolve versoes upstream, detecta mudancas e gera artefatos de release para GitHub Actions."
    )
    parser.add_argument(
        "--profiles-file",
        default="pack_profiles.json",
        help="Caminho do arquivo JSON de perfis (padrao: pack_profiles.json).",
    )
    parser.add_argument(
        "--profile-id",
        required=True,
        help="ID do perfil em pack_profiles.json (ex.: latest, ams-1.11.0).",
    )
    parser.add_argument(
        "--repo",
        default=os.environ.get("GITHUB_REPOSITORY", "arthur-madureira/switch-sd-card"),
        help="Repositorio GitHub owner/repo usado para montar as URLs diretas do release.",
    )
    parser.add_argument(
        "--output-dir",
        help="Diretorio de saida para os artefatos (padrao: dist/<profile-id>).",
    )
    parser.add_argument(
        "--previous-versions-file",
        help="Caminho para o versions.json publicado anteriormente na release.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Forca o rebuild mesmo se o fingerprint coincidir com o anterior.",
    )
    parser.add_argument(
        "--block-misaligned",
        action="store_true",
        help="Adia a publicacao quando hekate ainda estiver abaixo do HOS suportado pelo Atmosphere.",
    )
    parser.add_argument(
        "--github-output",
        help="Caminho do arquivo GITHUB_OUTPUT para exportar variaveis do step.",
    )
    return parser.parse_args()


def main() -> int:
    try:
        args = parse_args()
        profile = get_profile(Path(args.profiles_file), args.profile_id)
        output_dir = Path(args.output_dir) if args.output_dir else Path("dist") / profile.id
        previous_versions_path = Path(args.previous_versions_file) if args.previous_versions_file else None
        github_output_path = Path(args.github_output) if args.github_output else None

        outputs = run_ci_release(
            profile=profile,
            repo=args.repo,
            output_dir=output_dir,
            previous_versions_file=previous_versions_path,
            force=args.force,
            block_misaligned=args.block_misaligned,
            github_output=github_output_path,
        )
        print(f"Resultado ({profile.id}): changed={outputs['changed']} fingerprint={outputs['fingerprint'][:12]}")
        return 0
    except KeyboardInterrupt:
        print("\nOperacao cancelada pelo usuario.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
