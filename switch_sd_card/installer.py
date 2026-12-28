from __future__ import annotations

import shutil
from pathlib import Path

from .constants import DEFAULT_KEFIR_REF, kefir_archive_url
from .fs_utils import safe_extract, sanitize_path_fragment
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
        if spec.overwrite_existing:
            shutil.copytree(source_path, target_path, dirs_exist_ok=True)
            return

        for src_item in source_path.rglob("*"):
            rel_path = src_item.relative_to(source_path)
            dst_item = target_path / rel_path
            if src_item.is_dir():
                dst_item.mkdir(parents=True, exist_ok=True)
            elif not dst_item.exists():
                dst_item.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_item, dst_item)
        return

    if not spec.overwrite_existing and target_path.exists():
        return

    target_path.parent.mkdir(parents=True, exist_ok=True)
    if spec.transform:
        content = source_path.read_text(encoding="utf-8", errors="replace")
        target_path.write_text(apply_text_transform(spec.transform, content), encoding="utf-8")
        return

    shutil.copy2(source_path, target_path)


def prepare_kefir_repo_snapshot(
    downloads_dir: Path,
    client: UpstreamClient,
    kefir_ref: str = DEFAULT_KEFIR_REF,
) -> Path:
    ref_fragment = sanitize_path_fragment(kefir_ref)
    archive_path = downloads_dir / f"kefir-{ref_fragment}.zip"
    extracted_root = downloads_dir / f"_kefir_repo_{ref_fragment}"

    if extracted_root.exists():
        existing_source_root = next((p for p in extracted_root.glob("*/kefir") if p.is_dir()), None)
        if existing_source_root is not None:
            return existing_source_root

    if not archive_path.exists():
        client.download_file(kefir_archive_url(kefir_ref), archive_path)

    extracted_root.mkdir(parents=True, exist_ok=True)
    safe_extract(archive_path, extracted_root)

    source_root = next((p for p in extracted_root.glob("*/kefir") if p.is_dir()), None)
    if source_root is None:
        raise RuntimeError(
            f"Nao consegui localizar a pasta 'kefir' dentro do arquivo do repositorio do Kefir (ref: {kefir_ref})."
        )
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
    kefir_ref: str = DEFAULT_KEFIR_REF,
) -> tuple[InstalledItem, list[str]]:
    source_root = prepare_kefir_repo_snapshot(downloads_dir, client, kefir_ref=kefir_ref)
    applied_paths = install_repo_copy_specs(output_dir, source_root, safe_copy_specs)
    ref_fragment = sanitize_path_fragment(kefir_ref)

    return (
        InstalledItem(
            name="Camada de configs neutras do repositorio Kefir",
            repo="rashevskyv/kefir",
            tag=kefir_ref,
            asset_name=f"kefir-{ref_fragment}.zip",
            download_url=kefir_archive_url(kefir_ref),
        ),
        applied_paths,
    )
