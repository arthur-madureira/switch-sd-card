from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .constants import DEFAULT_KEFIR_REF


@dataclass(frozen=True)
class AssetSpec:
    repo: str
    display_name: str
    release_tag: str | None = None
    release_resolver: str | None = None
    generator: str | None = None
    exact_name: str | None = None
    prefix: str | None = None
    suffix: str | None = None
    contains: str | None = None
    extract: bool = False
    install_to: tuple[str, ...] = ()
    readme_matches: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    post_install: str | None = None
    repo_copy_specs: tuple["RepoCopySpec", ...] = ()


@dataclass(frozen=True)
class RepoCopySpec:
    source_rel: str
    dest_rel: str
    is_dir: bool = False
    transform: str | None = None
    overwrite_existing: bool = True


@dataclass(frozen=True)
class InstalledItem:
    name: str
    repo: str
    tag: str
    asset_name: str
    download_url: str


@dataclass(frozen=True)
class BuildOptions:
    output_dir: Path
    keep_downloads: bool
    apply_safe_configs: bool
    release_overrides: dict[str, str] = field(default_factory=dict)
    kefir_ref: str = DEFAULT_KEFIR_REF


@dataclass(frozen=True)
class BuildResult:
    output_dir: Path
    readme_section: list[str]
    selected_specs: list[AssetSpec]
    installed_items: list[InstalledItem]
    applied_safe_paths: list[str]
