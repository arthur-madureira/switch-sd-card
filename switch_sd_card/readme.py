from __future__ import annotations

import re


def extract_kefir_composition_section(readme_text: str) -> list[str]:
    capture = False
    lines: list[str] = []
    for line in readme_text.splitlines():
        if line.strip() == "## Kefir composition":
            capture = True
            continue
        if capture and line.startswith("## "):
            break
        if capture:
            lines.append(line.rstrip())
    return [line for line in lines if line.strip()]


def normalize_readme_line(line: str) -> str:
    text = line.strip()
    text = re.sub(r"^\d+\.\s*", "", text)
    text = re.sub(r"^[*-]\s*", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.replace("**", "")
    return text.strip()
