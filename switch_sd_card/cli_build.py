from __future__ import annotations

import argparse
import sys
import urllib.error
from pathlib import Path

from .builder import (
    build_pack,
    get_readme_section,
    print_component_catalog,
    prompt_atmosphere_version,
    prompt_multi_select,
    resolve_selected_output_dir,
)
from .constants import ATMOSPHERE_REPO, DEFAULT_KEFIR_REF
from .catalog import SUPPORTED_COMPONENTS
from .fs_utils import resolve_output_path
from .http import UpstreamClient
from .models import BuildOptions


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Monta um pacote no estilo do Kefir usando componentes de terceiros "
            "a partir das releases oficiais/upstream."
        )
    )
    parser.add_argument(
        "output",
        nargs="?",
        help="Pasta de destino que representa a raiz do microSD ou um diretorio local.",
    )
    parser.add_argument(
        "--keep-downloads",
        action="store_true",
        help="Mantem os arquivos baixados em '_downloads' dentro da pasta de destino.",
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help="Baixa todos os componentes suportados sem perguntar.",
    )
    parser.add_argument(
        "--list-only",
        action="store_true",
        help="Lista os componentes suportados e os excluidos sem baixar nada.",
    )
    parser.add_argument(
        "--skip-kefir-safe-configs",
        action="store_true",
        help="Nao aplica a camada de configs neutras extraidas do repositorio do Kefir.",
    )
    parser.add_argument(
        "--atmosphere-version",
        help="Tag especifica para a release do Atmosphere/fusee (padrao: release mais recente).",
    )
    parser.add_argument(
        "--kefir-ref",
        default=DEFAULT_KEFIR_REF,
        help=(
            "Branch ou tag do repositorio rashevskyv/kefir usada como referencia "
            "de README, configs neutras, Linkalho e scripts do Uberhand "
            "(ex.: 807 para AMS 1.11.0 / HOS 22.0.0)."
        ),
    )
    parser.add_argument(
        "--release-tag",
        action="append",
        default=[],
        metavar="ALVO=TAG",
        help=(
            "Override generico de release por repo ou nome do componente. "
            "Ex.: --release-tag Atmosphere-NX/Atmosphere=1.8.0"
        ),
    )
    return parser.parse_args()


def parse_release_overrides(args: argparse.Namespace) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for raw_value in args.release_tag:
        if "=" not in raw_value:
            raise RuntimeError(
                f"Override invalido '{raw_value}'. Use o formato ALVO=TAG."
            )
        key, value = raw_value.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key or not value:
            raise RuntimeError(
                f"Override invalido '{raw_value}'. Use o formato ALVO=TAG."
            )
        overrides[key] = value

    if args.atmosphere_version:
        overrides[ATMOSPHERE_REPO] = args.atmosphere_version.strip()
    return overrides


def run(args: argparse.Namespace, base_dir: Path | None = None) -> int:
    client = UpstreamClient()
    apply_safe_configs = not args.skip_kefir_safe_configs
    release_overrides = parse_release_overrides(args)

    print("Lendo a composicao atual do README do Kefir...")
    readme_section = get_readme_section(client, kefir_ref=args.kefir_ref)
    print_component_catalog(readme_section, apply_safe_configs, print)
    if args.list_only:
        return 0

    selected_specs = list(SUPPORTED_COMPONENTS) if args.non_interactive else prompt_multi_select(SUPPORTED_COMPONENTS, input, print)
    if not selected_specs:
        print("Nenhum componente selecionado.")
        return 0

    if not args.non_interactive and ATMOSPHERE_REPO not in release_overrides:
        atmosphere_tag = prompt_atmosphere_version(selected_specs, input, print)
        if atmosphere_tag:
            release_overrides[ATMOSPHERE_REPO] = atmosphere_tag

    if args.output:
        output_dir = resolve_output_path(args.output, base_dir)
    else:
        output_dir = resolve_selected_output_dir(
            client,
            selected_specs,
            release_overrides,
            base_dir,
        )

    print()
    print(f"Destino: {output_dir}")

    result = build_pack(
        BuildOptions(
            output_dir=output_dir,
            keep_downloads=args.keep_downloads,
            apply_safe_configs=apply_safe_configs,
            release_overrides=release_overrides,
            kefir_ref=args.kefir_ref,
        ),
        selected_specs,
        client=client,
        log=print,
        readme_section=readme_section,
    )

    print("Concluido.")
    print(f"Pacote gerado em: {result.output_dir}")
    return 0


def main() -> int:
    try:
        return run(parse_args(), base_dir=Path.cwd())
    except KeyboardInterrupt:
        print("\nOperacao cancelada pelo usuario.", file=sys.stderr)
        return 130
    except urllib.error.HTTPError as exc:
        print(f"Erro HTTP ao acessar upstream: {exc}", file=sys.stderr)
        if exc.code == 403:
            print(
                "Dica: se voce bater no limite da API do GitHub, defina a variavel de ambiente GITHUB_TOKEN.",
                file=sys.stderr,
            )
        return 1
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
