from __future__ import annotations

from pathlib import Path

from .catalog import EXCLUDED_COMPONENTS
from .constants import DEFAULT_KEFIR_REF, kefir_readme_url
from .models import AssetSpec, InstalledItem


def write_manifest(
    destination: Path,
    readme_section: list[str],
    selected_specs: list[AssetSpec],
    installed_items: list[InstalledItem],
    applied_kefir_safe_paths: list[str],
    kefir_ref: str = DEFAULT_KEFIR_REF,
) -> None:
    lines = [
        "Pacote estilo Kefir montado por build_kefir_like_pack.py",
        "",
        f"Referencia do Kefir (tag/branch): {kefir_ref}",
        "README do Kefir usado como referencia de composicao:",
        kefir_readme_url(kefir_ref),
        "",
        "Secao 'Kefir composition' capturada no momento da execucao:",
        "",
    ]

    lines.extend(readme_section)
    lines.extend(["", "Componentes suportados selecionados:"])

    for spec in selected_specs:
        lines.append(f"- {spec.display_name} [{spec.repo}]")
        for note in spec.notes:
            lines.append(f"  nota: {note}")

    if applied_kefir_safe_paths:
        lines.extend(["", "Arquivos neutros aplicados do repositorio do Kefir:"])
        for path in applied_kefir_safe_paths:
            lines.append(f"- {path}")

    lines.extend(["", "Downloads instalados:", ""])
    for item in installed_items:
        lines.extend(
            [
                f"Nome: {item.name}",
                f"Repositorio/origem: {item.repo}",
                f"Release: {item.tag}",
                f"Asset: {item.asset_name}",
                f"URL: {item.download_url}",
                "",
            ]
        )

    lines.append("Itens excluidos deste builder:")
    for name, reason in EXCLUDED_COMPONENTS:
        lines.append(f"- {name}: {reason}")

    (destination / "kefir_like_manifest.txt").write_text("\n".join(lines), encoding="utf-8")
