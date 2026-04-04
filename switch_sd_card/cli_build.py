from __future__ import annotations

import argparse
import sys
import urllib.error
from pathlib import Path

from .builder import (
    build_pack,
    get_readme_section,
    print_component_catalog,
    prompt_multi_select,
    resolve_default_output_dir,
)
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
    return parser.parse_args()


def run(args: argparse.Namespace, base_dir: Path | None = None) -> int:
    client = UpstreamClient()
    apply_safe_configs = not args.skip_kefir_safe_configs

    print("Lendo a composicao atual do README do Kefir...")
    readme_section = get_readme_section(client)
    print_component_catalog(readme_section, apply_safe_configs, print)
    if args.list_only:
        return 0

    output_dir = resolve_output_path(args.output, base_dir) if args.output else resolve_default_output_dir(client, base_dir)
    print()
    print(f"Destino: {output_dir}")

    selected_specs = list(SUPPORTED_COMPONENTS) if args.non_interactive else prompt_multi_select(SUPPORTED_COMPONENTS, input, print)
    if not selected_specs:
        print("Nenhum componente selecionado.")
        return 0

    result = build_pack(
        BuildOptions(
            output_dir=output_dir,
            keep_downloads=args.keep_downloads,
            apply_safe_configs=apply_safe_configs,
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
