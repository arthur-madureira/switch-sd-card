from __future__ import annotations

from dataclasses import replace
import shutil
import tempfile
from pathlib import Path
from typing import Callable

from .catalog import EXCLUDED_COMPONENTS, KEFIR_SAFE_COPY_SPECS, SUPPORTED_COMPONENTS
from .constants import ATMOSPHERE_REPO, DEFAULT_KEFIR_REF, kefir_archive_url, kefir_readme_url
from .fs_utils import default_output_path, sanitize_path_fragment
from .generated import install_generated_component
from .http import UpstreamClient, pick_asset
from .installer import apply_kefir_safe_configs, install_asset, install_repo_copy_specs, prepare_kefir_repo_snapshot
from .manifest import write_manifest
from .models import AssetSpec, BuildOptions, BuildResult, InstalledItem
from .readme import extract_kefir_composition_section, normalize_readme_line


def get_readme_section(client: UpstreamClient, kefir_ref: str = DEFAULT_KEFIR_REF) -> list[str]:
    readme_text = client.fetch_text(kefir_readme_url(kefir_ref))
    readme_section = extract_kefir_composition_section(readme_text)
    if not readme_section:
        raise RuntimeError("Nao consegui extrair a secao 'Kefir composition' do README.")
    return readme_section


def resolve_default_output_dir(client: UpstreamClient, base_dir: Path | None = None) -> Path:
    atmosphere_spec = next(spec for spec in SUPPORTED_COMPONENTS if spec.repo == ATMOSPHERE_REPO and spec.extract)
    release = client.resolve_release(atmosphere_spec)
    return default_output_path(str(release.get("tag_name") or "atmosphere"), base_dir=base_dir)


def get_release_override(spec: AssetSpec, release_overrides: dict[str, str]) -> str | None:
    return release_overrides.get(spec.display_name) or release_overrides.get(spec.repo)


def apply_release_overrides(
    specs: list[AssetSpec],
    release_overrides: dict[str, str],
) -> list[AssetSpec]:
    updated_specs: list[AssetSpec] = []
    for spec in specs:
        override_tag = get_release_override(spec, release_overrides)
        if override_tag is None:
            updated_specs.append(spec)
            continue
        if spec.release_resolver is not None or spec.repo_copy_specs or spec.generator is not None:
            raise RuntimeError(
                f"O componente '{spec.display_name}' nao aceita override de tag."
            )
        updated_specs.append(replace(spec, release_tag=override_tag))
    return updated_specs


def resolve_selected_output_dir(
    client: UpstreamClient,
    selected_specs: list[AssetSpec],
    release_overrides: dict[str, str],
    base_dir: Path | None = None,
) -> Path:
    effective_specs = apply_release_overrides(selected_specs, release_overrides)
    atmosphere_spec = next(
        (spec for spec in effective_specs if spec.repo == ATMOSPHERE_REPO and spec.extract),
        None,
    )
    if atmosphere_spec is None:
        return resolve_default_output_dir(client, base_dir)

    release = client.resolve_release(atmosphere_spec)
    return default_output_path(str(release.get("tag_name") or "atmosphere"), base_dir=base_dir)


def prompt_atmosphere_version(
    specs: list[AssetSpec],
    input_fn: Callable[[str], str],
    output: Callable[[str], None],
) -> str | None:
    if not any(spec.repo == ATMOSPHERE_REPO for spec in specs):
        return None

    output("")
    output("Versao do Atmosphere")
    output("Enter = usar a release mais recente.")
    raw = input_fn("Tag do Atmosphere (ex.: 1.8.0 ou v1.8.0): ").strip()
    return raw or None


def print_component_catalog(
    readme_section: list[str],
    apply_kefir_safe_configs_flag: bool,
    output: Callable[[str], None],
) -> None:
    output("Composicao do README do Kefir detectada:")
    for raw_line in readme_section:
        output(f"  {normalize_readme_line(raw_line)}")

    output("")
    output("Componentes que este script consegue reproduzir:")
    for index, spec in enumerate(SUPPORTED_COMPONENTS, start=1):
        output(f"  {index}. {spec.display_name} [{spec.repo}]")

    output("")
    if apply_kefir_safe_configs_flag:
        output("Camada adicional aplicada do repositorio do Kefir:")
        for spec in KEFIR_SAFE_COPY_SPECS:
            output(f"  - {spec.dest_rel}")
        output("")

    output("Componentes que ficam de fora:")
    for name, reason in EXCLUDED_COMPONENTS:
        output(f"  - {name}: {reason}")


def prompt_multi_select(
    specs: tuple[AssetSpec, ...],
    input_fn: Callable[[str], str],
    output: Callable[[str], None],
) -> list[AssetSpec]:
    output("")
    output("Selecione os componentes suportados que deseja incluir.")
    output("Digite os numeros separados por virgula. Enter = todos os suportados.")
    for index, spec in enumerate(specs, start=1):
        output(f"  {index}. {spec.display_name}")

    while True:
        raw = input_fn("> ").strip()
        if not raw:
            return list(specs)

        selected_indexes: list[int] = []
        try:
            for chunk in raw.split(","):
                value = int(chunk.strip())
                if not 1 <= value <= len(specs):
                    raise ValueError
                if value not in selected_indexes:
                    selected_indexes.append(value)
        except ValueError:
            output("Selecao invalida. Exemplo: 1,2,4")
            continue

        return [specs[index - 1] for index in selected_indexes]


def build_pack(
    options: BuildOptions,
    selected_specs: list[AssetSpec],
    client: UpstreamClient | None = None,
    log: Callable[[str], None] | None = None,
    readme_section: list[str] | None = None,
) -> BuildResult:
    client = client or UpstreamClient()
    kefir_ref = options.kefir_ref
    readme_section = readme_section or get_readme_section(client, kefir_ref=kefir_ref)
    effective_specs = apply_release_overrides(selected_specs, options.release_overrides)
    output_dir = options.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    downloads_dir = output_dir / "_downloads" if options.keep_downloads else Path(tempfile.mkdtemp(prefix="kefir_like_"))
    downloads_dir.mkdir(parents=True, exist_ok=True)

    installed_items: list[InstalledItem] = []
    applied_kefir_safe_paths: list[str] = []
    kefir_source_roots: dict[str, Path] = {}

    try:
        if log:
            log("")
            log(f"Baixando para {downloads_dir} ...")

        for spec in effective_specs:
            if spec.generator is not None:
                if log:
                    log(f"  - {spec.display_name}: gerando conteudo")
                installed_items.append(install_generated_component(output_dir, downloads_dir, spec, client=client))
                continue

            if spec.repo_copy_specs:
                target_ref = spec.release_tag or kefir_ref
                if target_ref not in kefir_source_roots:
                    kefir_source_roots[target_ref] = prepare_kefir_repo_snapshot(
                        downloads_dir,
                        client,
                        kefir_ref=target_ref,
                    )
                applied_paths = install_repo_copy_specs(
                    output_dir,
                    kefir_source_roots[target_ref],
                    spec.repo_copy_specs,
                )
                if log:
                    log(f"  - {spec.display_name}: {', '.join(applied_paths)}")
                installed_items.append(
                    InstalledItem(
                        name=spec.display_name,
                        repo=spec.repo,
                        tag=target_ref,
                        asset_name=f"kefir-{sanitize_path_fragment(target_ref)}.zip",
                        download_url=kefir_archive_url(target_ref),
                    )
                )
                continue

            release = client.resolve_release(spec)
            asset = pick_asset(release, spec)
            asset_name = asset["name"]
            download_url = asset["browser_download_url"]
            local_path = downloads_dir / asset_name

            if log:
                log(f"  - {spec.display_name}: {asset_name}")
            client.download_file(download_url, local_path)
            install_asset(output_dir, local_path, spec)

            installed_items.append(
                InstalledItem(
                    name=spec.display_name,
                    repo=spec.repo,
                    tag=str(release["tag_name"]),
                    asset_name=asset_name,
                    download_url=download_url,
                )
            )

        if options.apply_safe_configs:
            if log:
                log("  - aplicando configs neutras do repositorio do Kefir")
            manifest_item, applied_kefir_safe_paths = apply_kefir_safe_configs(
                output_dir,
                downloads_dir,
                KEFIR_SAFE_COPY_SPECS,
                client,
                kefir_ref=kefir_ref,
            )
            installed_items.append(manifest_item)

        if log:
            log("")
            log("Gravando manifesto...")
        write_manifest(
            output_dir,
            readme_section,
            effective_specs,
            installed_items,
            applied_kefir_safe_paths,
            kefir_ref=kefir_ref,
        )
    finally:
        if not options.keep_downloads and downloads_dir.exists():
            shutil.rmtree(downloads_dir, ignore_errors=True)

    return BuildResult(
        output_dir=output_dir,
        readme_section=readme_section,
        selected_specs=effective_specs,
        installed_items=installed_items,
        applied_safe_paths=applied_kefir_safe_paths,
    )
