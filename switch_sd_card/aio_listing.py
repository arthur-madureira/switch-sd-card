from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from .catalog import KEFIR_SAFE_COPY_SPECS, SUPPORTED_COMPONENTS
from .constants import DEFAULT_KEFIR_REF, NXLINKS_URL
from .http import UpstreamClient, pick_asset
from .models import AssetSpec


BUILTIN_COMPONENTS = {
    "Atmosphere (substitui Kefirosphere)": {
        "menu": "CFWs > Atmosphere",
        "nxlinks_path": ("cfws", "Atmosphere"),
        "note": "Ja existe no AIO como CFW nativo.",
    },
    "fusee.bin": {
        "menu": "Bootloaders > payloads > fusee.bin",
        "nxlinks_path": ("payloads", "fusee.bin"),
        "note": "Ja existe no AIO como payload nativo.",
    },
    "hekate + Nyx": {
        "menu": "Bootloaders > hekate",
        "nxlinks_path": ("hekate",),
        "note": "Ja existe no AIO como bootloader nativo.",
    },
    "payload do hekate": {
        "menu": "Bootloaders > hekate",
        "nxlinks_path": ("hekate",),
        "note": (
            "Coberto pelo ZIP do hekate no AIO; o fluxo do AIO ainda usa "
            "copy_files.txt para popular /bootloader/payloads/hekate.bin a partir de update.bin."
        ),
    },
    "TegraExplorer": {
        "menu": "Bootloaders > payloads > TegraExplorer.bin",
        "nxlinks_path": ("payloads", "TegraExplorer.bin"),
        "note": "Ja existe no AIO como payload nativo.",
    },
}


def first_mapping_entry(mapping: dict[str, str]) -> tuple[str, str]:
    for key, value in mapping.items():
        return key, value
    raise RuntimeError("Mapa vazio ao procurar entrada em nx-links.")


def get_nxlinks_url(nxlinks: dict[str, Any], path: tuple[str, ...]) -> tuple[str, str]:
    node: Any = nxlinks
    for key in path:
        node = node[key]
    if isinstance(node, dict):
        return first_mapping_entry(node)
    if isinstance(node, str):
        return path[-1], node
    raise RuntimeError(f"Caminho invalido em nx-links: {'/'.join(path)}")


def write_custom_packs_json(destination: Path, misc_entries: dict[str, str]) -> Path:
    payload = {
        "ams": {},
        "misc": misc_entries,
    }
    json_path = destination / "aio-switch-updater-upstream-custom_packs.json"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return json_path


def write_report(
    destination: Path,
    builtin_items: list[dict[str, str]],
    misc_items: list[dict[str, str]],
    unsupported_items: list[dict[str, str]],
) -> Path:
    lines = [
        "# AIO upstream listing",
        "",
        "Este relatorio separa os componentes do build_kefir_like_pack.py em:",
        "- itens ja cobertos nativamente pelo AIO-Switch-Updater",
        "- itens que podem entrar em custom_packs.json usando ZIP direto do upstream",
        "- itens que nao cabem no custom_packs.json sem reempacotamento ou alteracao do AIO",
        "",
        "## Ja cobertos pelo AIO",
        "",
    ]

    for item in builtin_items:
        lines.extend(
            [
                f"- {item['name']}",
                f"  menu: {item['menu']}",
                f"  origem atual do AIO: {item['url']}",
                f"  observacao: {item['note']}",
            ]
        )

    lines.extend(["", "## Podem entrar em custom_packs.json", ""])
    for item in misc_items:
        lines.extend(
            [
                f"- {item['name']}",
                f"  tipo: misc",
                f"  asset: {item['asset_name']}",
                f"  origem: {item['repo']}",
                f"  url: {item['url']}",
            ]
        )

    lines.extend(["", "## Nao cabem direto no custom_packs.json", ""])
    for item in unsupported_items:
        lines.extend(
            [
                f"- {item['name']}",
                f"  origem: {item['repo']}",
                f"  motivo: {item['reason']}",
            ]
        )

    lines.extend(
        [
            "",
            "## Camada de configs do repo Kefir",
            "",
            "Os itens abaixo nao sao releases instalaveis 1 a 1 pelo AIO; sao copias/transformacoes aplicadas pelo builder:",
        ]
    )
    for spec in KEFIR_SAFE_COPY_SPECS:
        lines.append(f"- {spec.dest_rel}")

    report_path = destination / "aio-switch-updater-upstream-listing.md"
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


def classify_components(
    specs: tuple[AssetSpec, ...] | list[AssetSpec],
    client: UpstreamClient,
    nxlinks: dict[str, Any],
) -> tuple[list[dict[str, str]], list[dict[str, str]], list[dict[str, str]], dict[str, str]]:
    builtin_items: list[dict[str, str]] = []
    misc_items: list[dict[str, str]] = []
    unsupported_items: list[dict[str, str]] = []
    misc_json_entries: dict[str, str] = {}

    for spec in specs:
        builtin = BUILTIN_COMPONENTS.get(spec.display_name)
        if builtin is not None:
            asset_name, url = get_nxlinks_url(nxlinks, builtin["nxlinks_path"])
            builtin_items.append(
                {
                    "name": spec.display_name,
                    "menu": builtin["menu"],
                    "asset_name": asset_name,
                    "url": url,
                    "note": builtin["note"],
                }
            )
            continue

        if spec.generator is not None:
            unsupported_items.append(
                {
                    "name": spec.display_name,
                    "repo": spec.repo,
                    "reason": "componente gerado dinamicamente pelo builder (sem ZIP upstream direto).",
                }
            )
            continue

        if spec.repo_copy_specs:
            target_ref = spec.release_tag or DEFAULT_KEFIR_REF
            unsupported_items.append(
                {
                    "name": spec.display_name,
                    "repo": spec.repo,
                    "reason": (
                        f"arquivos copiados seletivamente do repositorio {spec.repo} "
                        f"(ref: {target_ref}), nao distribuido como ZIP standalone."
                    ),
                }
            )
            continue

        release = client.resolve_release(spec)
        asset = pick_asset(release, spec)
        asset_name = asset["name"]
        url = asset["browser_download_url"]

        if asset_name.lower().endswith(".zip"):
            misc_items.append(
                {
                    "name": spec.display_name,
                    "repo": spec.repo,
                    "asset_name": asset_name,
                    "url": url,
                }
            )
            misc_json_entries[spec.display_name] = url
            continue

        unsupported_items.append(
            {
                "name": spec.display_name,
                "repo": spec.repo,
                "reason": (
                    f"o asset upstream atual e '{asset_name}', que nao e ZIP; "
                    "o custom_packs.json do AIO baixa como archive e exige extracao de ZIP."
                ),
            }
        )

    return builtin_items, misc_items, unsupported_items, misc_json_entries


def main() -> int:
    try:
        destination = Path.cwd()
        client = UpstreamClient()
        nxlinks = client.fetch_json(NXLINKS_URL)

        builtin_items, misc_items, unsupported_items, misc_json_entries = classify_components(
            SUPPORTED_COMPONENTS,
            client,
            nxlinks,
        )

        json_path = write_custom_packs_json(destination, misc_json_entries)
        report_path = write_report(destination, builtin_items, misc_items, unsupported_items)

        print(f"Relatorio: {report_path}")
        print(f"JSON customizado: {json_path}")
        print(f"Itens nativos do AIO: {len(builtin_items)}")
        print(f"Itens adicionaveis em custom_packs.json: {len(misc_items)}")
        print(f"Itens que exigem reempacotamento ou patch no AIO: {len(unsupported_items)}")
        return 0
    except KeyboardInterrupt:
        print("\nOperacao cancelada pelo usuario.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
