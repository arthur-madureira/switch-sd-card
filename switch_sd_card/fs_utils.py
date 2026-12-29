from __future__ import annotations

import os
import re
import stat
import zipfile
from pathlib import Path
from string import ascii_uppercase


def list_available_drives() -> list[str]:
    return [f"{letter}:\\" for letter in ascii_uppercase if Path(f"{letter}:\\").exists()]


def resolve_output_path(raw_path: str, base_dir: Path | None = None) -> Path:
    candidate = Path(raw_path).expanduser()
    drive = candidate.drive

    if os.name == "nt" and drive:
        drive_root = Path(f"{drive}\\")
        if not drive_root.exists():
            available = ", ".join(list_available_drives()) or "nenhuma"
            raise RuntimeError(
                f"Unidade {drive_root} nao encontrada. Unidades disponiveis: {available}"
            )

    if candidate.is_absolute():
        return candidate

    return ((base_dir or Path.cwd()) / candidate).resolve()


def sanitize_path_fragment(text: str) -> str:
    sanitized = re.sub(r'[<>:"/\\|?*]+', "-", text).strip(" .")
    return sanitized or "atmosphere"


def default_output_path(tag_name: str, base_dir: Path | None = None) -> Path:
    version = sanitize_path_fragment(tag_name.removeprefix("v"))
    return (base_dir or Path.cwd()) / f"NSW-{version}"


def ensure_within_directory(directory: Path, target: Path) -> None:
    directory = directory.resolve()
    target = target.resolve()
    if os.path.commonpath([str(directory), str(target)]) != str(directory):
        raise RuntimeError(f"Caminho inseguro no zip: {target}")


def verify_zip_integrity(zip_path: Path) -> None:
    with zipfile.ZipFile(zip_path) as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise RuntimeError(f"ZIP corrompido ({zip_path.name}): entrada invalida '{bad_member}'")


def _is_zip_symlink(member: zipfile.ZipInfo) -> bool:
    mode = (member.external_attr >> 16) & 0o170000
    return stat.S_ISLNK(mode)


def safe_extract(zip_path: Path, destination: Path) -> None:
    with zipfile.ZipFile(zip_path) as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise RuntimeError(f"ZIP corrompido ({zip_path.name}): entrada invalida '{bad_member}'")

        for member in archive.infolist():
            if _is_zip_symlink(member):
                raise RuntimeError(f"Symlink inseguro no zip: {member.filename}")
            if member.filename.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", member.filename):
                raise RuntimeError(f"Caminho absoluto inseguro no zip: {member.filename}")
            member_path = destination / member.filename
            ensure_within_directory(destination, member_path)
        archive.extractall(destination)
