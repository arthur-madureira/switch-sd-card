from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path

from .constants import PLACEHOLDER_URL


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Empacota a saida do build_kefir_like_pack.py em um ZIP compativel com "
            "o AIO-Switch-Updater e gera um custom_packs.json de exemplo."
        )
    )
    parser.add_argument("input_dir", help="Diretorio que representa a raiz do SD gerada pelo build_kefir_like_pack.py.")
    parser.add_argument("--output-dir", help="Diretorio onde o ZIP e o JSON de exemplo serao gravados. Padrao: pasta pai do input.")
    parser.add_argument("--display-name", help="Nome exibido no AIO-Switch-Updater. Padrao: '[PACK] <nome-da-pasta>'.")
    parser.add_argument("--direct-url", help="URL direta do ZIP hospedado. Se omitida, o JSON sera gerado com um placeholder.")
    parser.add_argument("--zip-name", help="Nome do arquivo ZIP gerado. Padrao: '<nome-da-pasta>-aio-switch-updater.zip'.")
    return parser.parse_args()


def resolve_path(raw_path: str) -> Path:
    return Path(raw_path).expanduser().resolve()


def default_display_name(input_dir: Path) -> str:
    return f"[PACK] {input_dir.name}"


def default_zip_name(input_dir: Path) -> str:
    return f"{input_dir.name}-aio-switch-updater.zip"


def iter_files(root: Path) -> list[Path]:
    return sorted(path for path in root.rglob("*") if path.is_file() and "_downloads" not in path.parts)


def ensure_output_is_safe(input_dir: Path, output_dir: Path) -> None:
    try:
        common = Path(os.path.commonpath([str(input_dir), str(output_dir)]))
    except ValueError:
        return
    if common == input_dir:
        raise RuntimeError(
            "O diretorio de saida nao pode ficar dentro do pacote de entrada, para evitar incluir o ZIP nele mesmo."
        )


def create_zip(input_dir: Path, zip_path: Path) -> tuple[int, int]:
    files = iter_files(input_dir)
    total_size = 0

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for file_path in files:
            relative_path = file_path.relative_to(input_dir)
            archive.write(file_path, arcname=relative_path.as_posix())
            total_size += file_path.stat().st_size

    return len(files), total_size


def write_custom_packs_template(destination: Path, display_name: str, direct_url: str | None) -> Path:
    json_path = destination / "aio-switch-updater-custom_packs.json"
    payload = {
        "ams": {display_name: direct_url or PLACEHOLDER_URL},
        "misc": {},
    }
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    return json_path


def main() -> int:
    try:
        args = parse_args()
        input_dir = resolve_path(args.input_dir)
        if not input_dir.is_dir():
            raise RuntimeError(f"Diretorio de entrada nao encontrado: {input_dir}")

        output_dir = resolve_path(args.output_dir) if args.output_dir else input_dir.parent
        output_dir.mkdir(parents=True, exist_ok=True)
        ensure_output_is_safe(input_dir, output_dir)

        display_name = args.display_name or default_display_name(input_dir)
        zip_name = args.zip_name or default_zip_name(input_dir)
        zip_path = output_dir / zip_name

        file_count, total_size = create_zip(input_dir, zip_path)
        json_path = write_custom_packs_template(output_dir, display_name, args.direct_url)

        print(f"ZIP gerado: {zip_path}")
        print(f"Template custom_packs.json: {json_path}")
        print(f"Nome no AIO: {display_name}")
        print(f"Arquivos incluidos: {file_count}")
        print(f"Tamanho somado dos arquivos: {total_size} bytes")
        if not args.direct_url:
            print("Aviso: o JSON foi gerado com uma URL placeholder. Substitua pela URL direta do ZIP hospedado.")
        print()
        print("Use a entrada gerada na secao 'ams' do AIO-Switch-Updater.")
        print("O prefixo [PACK] evita que o AIO pergunte para baixar Hekate separadamente.")
        return 0
    except KeyboardInterrupt:
        print("\nOperacao cancelada pelo usuario.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1
