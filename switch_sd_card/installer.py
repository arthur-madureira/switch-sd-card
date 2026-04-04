from __future__ import annotations

import shutil
from pathlib import Path

from .constants import KEFIR_ARCHIVE_URL
from .fs_utils import safe_extract
from .hooks import apply_text_transform, run_post_install
from .http import UpstreamClient
from .models import AssetSpec, InstalledItem, RepoCopySpec


def install_asset(output_dir: Path, downloaded_file: Path, spec: AssetSpec) -> None:
    if spec.extract:
        safe_extract(downloaded_file, output_dir)

    for relative_path in spec.install_to:
        target = output_dir / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(downloaded_file, target)

    run_post_install(spec.post_install, output_dir, downloaded_file)


def copy_repo_entry(source_root: Path, output_dir: Path, spec: RepoCopySpec) -> None:
    source_path = source_root / spec.source_rel
    target_path = output_dir / spec.dest_rel

    if not source_path.exists():
        raise RuntimeError(f"Arquivo esperado no repo do Kefir nao encontrado: {spec.source_rel}")

    if spec.is_dir:
        shutil.copytree(source_path, target_path, dirs_exist_ok=True)
        return

    target_path.parent.mkdir(parents=True, exist_ok=True)
    if spec.transform:
        content = source_path.read_text(encoding="utf-8", errors="replace")
        target_path.write_text(apply_text_transform(spec.transform, content), encoding="utf-8")
        return

    shutil.copy2(source_path, target_path)


def prepare_kefir_repo_snapshot(downloads_dir: Path, client: UpstreamClient) -> Path:
    archive_path = downloads_dir / "kefir-master.zip"
    extracted_root = downloads_dir / "_kefir_repo"
    source_root = extracted_root / "kefir-master" / "kefir"

    if source_root.exists():
        return source_root

    if not archive_path.exists():
        client.download_file(KEFIR_ARCHIVE_URL, archive_path)

    extracted_root.mkdir(parents=True, exist_ok=True)
    safe_extract(archive_path, extracted_root)

    if not source_root.exists():
        raise RuntimeError("Nao consegui localizar a pasta 'kefir' dentro do arquivo do repositorio do Kefir.")
    return source_root


def install_repo_copy_specs(
    output_dir: Path,
    source_root: Path,
    copy_specs: tuple[RepoCopySpec, ...],
) -> list[str]:
    applied_paths: list[str] = []
    for spec in copy_specs:
        copy_repo_entry(source_root, output_dir, spec)
        applied_paths.append(spec.dest_rel)
    return applied_paths


def apply_kefir_safe_configs(
    output_dir: Path,
    downloads_dir: Path,
    safe_copy_specs: tuple[RepoCopySpec, ...],
    client: UpstreamClient,
) -> tuple[InstalledItem, list[str]]:
    source_root = prepare_kefir_repo_snapshot(downloads_dir, client)
    applied_paths = install_repo_copy_specs(output_dir, source_root, safe_copy_specs)

    return (
        InstalledItem(
            name="Camada de configs neutras do repositorio Kefir",
            repo="rashevskyv/kefir",
            tag="master",
            asset_name="kefir-master.zip",
            download_url=KEFIR_ARCHIVE_URL,
        ),
        applied_paths,
    )
