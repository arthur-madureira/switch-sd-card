from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any

from .aio_export import create_zip, write_custom_packs_template
from .builder import apply_release_overrides, build_pack
from .catalog import SUPPORTED_COMPONENTS
from .constants import ATMOSPHERE_REPO, DEFAULT_KEFIR_REF, kefir_archive_url
from .fs_utils import sanitize_path_fragment
from .http import UpstreamClient, pick_asset
from .models import AssetSpec, BuildOptions, InstalledItem


@dataclass(frozen=True)
class PackProfile:
    id: str
    release_tag: str
    title: str
    atmosphere_version: str
    kefir_ref: str
    zip_name: str
    aio_display_name: str


def load_profiles(profiles_path: Path) -> list[PackProfile]:
    raw = json.loads(profiles_path.read_text(encoding="utf-8"))
    entries = raw.get("profiles")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError(f"Arquivo de perfis invalido ou vazio: {profiles_path}")

    profiles: list[PackProfile] = []
    for entry in entries:
        profiles.append(
            PackProfile(
                id=str(entry["id"]).strip(),
                release_tag=str(entry["release_tag"]).strip(),
                title=str(entry["title"]).strip(),
                atmosphere_version=str(entry.get("atmosphere_version") or "").strip(),
                kefir_ref=str(entry.get("kefir_ref") or DEFAULT_KEFIR_REF).strip(),
                zip_name=str(entry["zip_name"]).strip(),
                aio_display_name=str(entry["aio_display_name"]).strip(),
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


def resolve_component_versions(
    specs: tuple[AssetSpec, ...] | list[AssetSpec],
    profile: PackProfile,
    client: UpstreamClient,
) -> list[dict[str, str]]:
    effective_specs = apply_release_overrides(list(specs), build_release_overrides(profile))
    resolved: list[dict[str, str]] = []
    ref_fragment = sanitize_path_fragment(profile.kefir_ref)

    for spec in effective_specs:
        if spec.generator is not None:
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
            resolved.append(
                {
                    "name": spec.display_name,
                    "repo": spec.repo,
                    "tag": spec.release_tag or profile.kefir_ref,
                    "asset_name": f"kefir-{ref_fragment}.zip",
                    "download_url": kefir_archive_url(profile.kefir_ref),
                }
            )
            continue

        release = client.resolve_release(spec)
        asset = pick_asset(release, spec)
        resolved.append(
            {
                "name": spec.display_name,
                "repo": spec.repo,
                "tag": str(release["tag_name"]),
                "asset_name": str(asset["name"]),
                "download_url": str(asset["browser_download_url"]),
            }
        )

    return resolved


def compute_versions_fingerprint(
    profile: PackProfile,
    resolved_items: list[dict[str, str]],
) -> str:
    canonical = {
        "kefir_ref": profile.kefir_ref,
        "atmosphere_version": profile.atmosphere_version,
        "items": sorted(
            (
                {
                    "name": item.get("name", ""),
                    "repo": item.get("repo", ""),
                    "tag": item.get("tag", ""),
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


def load_previous_fingerprint(previous_versions_path: Path | None) -> str | None:
    if previous_versions_path is None or not previous_versions_path.is_file():
        return None
    try:
        payload = json.loads(previous_versions_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    fp = payload.get("fingerprint")
    return str(fp) if fp else None


def render_release_notes(
    profile: PackProfile,
    repo: str,
    installed_items: list[InstalledItem],
    built_at_utc: str,
    file_count: int,
    zip_size_bytes: int,
) -> str:
    direct_url = f"https://github.com/{repo}/releases/download/{profile.release_tag}/{profile.zip_name}"
    aio_url = f"https://github.com/{repo}/releases/download/{profile.release_tag}/aio-switch-updater-custom_packs.json"
    zip_mb = zip_size_bytes / (1024 * 1024)

    lines = [
        f"## {profile.title}",
        "",
        f"- **Perfil:** `{profile.id}`",
        f"- **Atmosphere:** `{profile.atmosphere_version or 'latest'}`",
        f"- **Kefir ref (configs/Linkalho/scripts):** `{profile.kefir_ref}`",
        f"- **Gerado em (UTC):** `{built_at_utc}`",
        f"- **Arquivos no ZIP:** `{file_count}` ({zip_mb:.1f} MB)",
        f"- **Download direto:** `{profile.zip_name}` ({direct_url})",
        f"- **AIO-Switch-Updater:** `aio-switch-updater-custom_packs.json` ({aio_url})",
        "",
        "### Componentes incluidos",
        "",
        "| Componente | Origem | Versao / Tag | Asset |",
        "| --- | --- | --- | --- |",
    ]
    for item in installed_items:
        lines.append(f"| {item.name} | `{item.repo}` | `{item.tag}` | `{item.asset_name}` |")

    lines.extend(
        [
            "",
            "Extraia o conteudo do ZIP diretamente na raiz do cartao microSD.",
        ]
    )
    return "\n".join(lines) + "\n"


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
    github_output: Path | None = None,
    client: UpstreamClient | None = None,
) -> dict[str, Any]:
    client = client or UpstreamClient()
    resolved_items = resolve_component_versions(SUPPORTED_COMPONENTS, profile, client)
    fingerprint = compute_versions_fingerprint(profile, resolved_items)
    previous_fp = load_previous_fingerprint(previous_versions_file)

    if previous_fp == fingerprint and not force:
        print(f"Nenhuma atualizacao upstream detectada para {profile.id}.")
        result_outputs = {
            "changed": "false",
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
        "title": profile.title,
        "atmosphere_version": profile.atmosphere_version or "latest",
        "kefir_ref": profile.kefir_ref,
        "built_at_utc": built_at_utc,
        "fingerprint": fingerprint,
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

    notes_path = output_dir / "release_notes.md"
    notes_path.write_text(
        render_release_notes(
            profile=profile,
            repo=repo,
            installed_items=build_result.installed_items,
            built_at_utc=built_at_utc,
            file_count=file_count,
            zip_size_bytes=zip_size_bytes,
        ),
        encoding="utf-8",
    )

    shutil.rmtree(pack_dir, ignore_errors=True)

    result_outputs = {
        "changed": "true",
        "release_tag": profile.release_tag,
        "release_title": profile.title,
        "fingerprint": fingerprint,
        "zip_path": str(zip_path),
        "manifest_path": str(manifest_dst),
        "aio_json_path": str(aio_json_path),
        "versions_path": str(versions_path),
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
