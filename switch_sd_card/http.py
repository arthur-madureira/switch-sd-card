from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable, TypeVar

from .constants import (
    GITHUB_COMMIT_API,
    GITHUB_RELEASE_API,
    GITHUB_TAG_RELEASE_API,
    TINFOIL_DOWNLOAD_PAGE_URL,
    USER_AGENT,
)
from .models import AssetSpec

TRANSIENT_HTTP_CODES = frozenset({429, 500, 502, 503, 504})
_T = TypeVar("_T")


def release_api_url(spec: AssetSpec) -> str:
    if spec.release_tag:
        return GITHUB_TAG_RELEASE_API.format(repo=spec.repo, tag=spec.release_tag)
    return GITHUB_RELEASE_API.format(repo=spec.repo)


def release_cache_key(spec: AssetSpec) -> str:
    if spec.release_resolver:
        return f"{spec.repo}@resolver:{spec.release_resolver}"
    return f"{spec.repo}@{spec.release_tag}" if spec.release_tag else spec.repo


def iter_release_tag_candidates(tag: str) -> tuple[str, ...]:
    normalized = tag.strip()
    if not normalized:
        return ()
    if normalized.startswith("v"):
        alternate = normalized.removeprefix("v")
    else:
        alternate = f"v{normalized}"
    if alternate == normalized:
        return (normalized,)
    return (normalized, alternate)


def pick_asset(release: dict[str, Any], spec: AssetSpec) -> dict[str, Any]:
    for asset in release.get("assets", []):
        name = asset["name"]
        if spec.exact_name and name != spec.exact_name:
            continue
        if spec.prefix and not name.startswith(spec.prefix):
            continue
        if spec.contains and spec.contains not in name:
            continue
        if spec.suffix and not name.endswith(spec.suffix):
            continue
        return asset
    raise RuntimeError(
        f"Nao encontrei o asset '{spec.display_name}' na release {release.get('tag_name')} de {spec.repo}."
    )


class UpstreamClient:
    def __init__(
        self,
        token: str | None = None,
        max_retries: int = 3,
        backoff_seconds: float = 1.0,
        timeout: float = 30.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._token = token or os.environ.get("GITHUB_TOKEN")
        self._max_retries = max(1, max_retries)
        self._backoff_seconds = backoff_seconds
        self._timeout = timeout
        self._sleep = sleep_fn
        self._release_cache: dict[str, dict[str, Any]] = {}
        self._commit_sha_cache: dict[tuple[str, str], str] = {}

    def make_headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": USER_AGENT,
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _open_with_retry(self, url: str, reader: Callable[[Any], _T]) -> _T:
        for attempt in range(self._max_retries):
            request = urllib.request.Request(url, headers=self.make_headers())
            try:
                with urllib.request.urlopen(request, timeout=self._timeout) as response:
                    return reader(response)
            except urllib.error.HTTPError as exc:
                if exc.code not in TRANSIENT_HTTP_CODES or attempt + 1 >= self._max_retries:
                    raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt + 1 >= self._max_retries:
                    raise

            self._sleep(self._backoff_seconds * (2**attempt))

        raise RuntimeError(f"Falha ao acessar {url} apos {self._max_retries} tentativas.")

    def fetch_text(self, url: str) -> str:
        return self._open_with_retry(url, lambda response: response.read().decode("utf-8", errors="replace"))

    def fetch_json(self, url: str) -> Any:
        return self._open_with_retry(url, lambda response: json.load(response))

    def download_file(self, url: str, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        part_path = destination.with_name(f".{destination.name}.part")

        def _write(response: Any) -> None:
            bytes_written = 0
            try:
                with part_path.open("wb") as handle:
                    while True:
                        chunk = response.read(65536)
                        if not chunk:
                            break
                        handle.write(chunk)
                        bytes_written += len(chunk)

                headers = getattr(response, "headers", None)
                content_length = headers.get("Content-Length") if headers is not None else None
                if content_length is not None:
                    try:
                        expected_bytes = int(str(content_length).strip())
                    except ValueError:
                        expected_bytes = None
                    if expected_bytes is not None and bytes_written != expected_bytes:
                        raise OSError(
                            f"Download truncado para {destination.name}: "
                            f"esperado {expected_bytes} bytes, recebido {bytes_written}"
                        )

                if destination.suffix.lower() == ".zip":
                    try:
                        with zipfile.ZipFile(part_path) as archive:
                            bad_member = archive.testzip()
                            if bad_member is not None:
                                raise OSError(
                                    f"ZIP corrompido ({destination.name}): entrada invalida '{bad_member}'"
                                )
                    except zipfile.BadZipFile as exc:
                        raise OSError(f"ZIP invalido baixado para {destination.name}: {exc}") from exc

                os.replace(part_path, destination)
            except Exception:
                part_path.unlink(missing_ok=True)
                raise

        self._open_with_retry(url, _write)

    def resolve_git_commit_sha(self, repo: str, ref: str) -> str:
        cache_key = (repo, ref)
        if cache_key not in self._commit_sha_cache:
            url = GITHUB_COMMIT_API.format(repo=repo, ref=urllib.parse.quote(ref, safe=""))
            payload = self.fetch_json(url)
            sha = str(payload.get("sha") or "").strip()
            if not sha:
                raise RuntimeError(f"Nao consegui resolver commit SHA para {repo}@{ref}.")
            self._commit_sha_cache[cache_key] = sha
        return self._commit_sha_cache[cache_key]

    def resolve_release(self, spec: AssetSpec) -> dict[str, Any]:
        cache_key = release_cache_key(spec)
        if cache_key not in self._release_cache:
            self._release_cache[cache_key] = self._fetch_release(spec)
        return self._release_cache[cache_key]

    def _fetch_release(self, spec: AssetSpec) -> dict[str, Any]:
        if spec.release_resolver is None:
            if spec.release_tag is None:
                return self.fetch_json(release_api_url(spec))

            last_error: urllib.error.HTTPError | None = None
            for candidate_tag in iter_release_tag_candidates(spec.release_tag):
                try:
                    return self.fetch_json(GITHUB_TAG_RELEASE_API.format(repo=spec.repo, tag=candidate_tag))
                except urllib.error.HTTPError as exc:
                    if exc.code != 404:
                        raise
                    last_error = exc

            if last_error is not None:
                raise last_error
            raise RuntimeError(f"Tag de release invalida para {spec.repo}: {spec.release_tag}")
        if spec.release_resolver == "tinfoil_self_installer":
            return self._resolve_tinfoil_self_installer_release()
        raise RuntimeError(f"Resolver de release desconhecido: {spec.release_resolver}")

    def _resolve_tinfoil_self_installer_release(self) -> dict[str, Any]:
        html = self.fetch_text(TINFOIL_DOWNLOAD_PAGE_URL)
        version_match = re.search(r"<h3>\s*Tinfoil v([^<]+)</h3>", html, flags=re.IGNORECASE)
        url_match = re.search(
            r'href="//([^"]*Tinfoil%20Self%20Installer[^"]*\.zip)"',
            html,
            flags=re.IGNORECASE,
        )
        if version_match is not None and url_match is not None:
            download_url = f"https://{url_match.group(1)}"
            asset_name = urllib.parse.unquote(download_url.rsplit("/", 1)[-1])
            return {
                "tag_name": f"v{version_match.group(1).strip()}",
                "assets": [
                    {
                        "name": asset_name,
                        "browser_download_url": download_url,
                    }
                ],
            }

        script_match = re.search(r'<script[^>]+src="(/assets/index-[^"]+\.js)"', html, flags=re.IGNORECASE)
        if script_match is not None:
            script_url = urllib.parse.urljoin(TINFOIL_DOWNLOAD_PAGE_URL, script_match.group(1))
            js_bundle = self.fetch_text(script_url)
            js_version_match = re.search(r'Tinfoil v([^`"<]+)', js_bundle)
            js_asset_match = re.search(r'(Tinfoil Self Installer[^`"\']*\.zip)', js_bundle)
            if js_version_match is not None and js_asset_match is not None:
                asset_name = js_asset_match.group(1).strip()
                download_url = f"https://tinfoil.io/repo/{urllib.parse.quote(asset_name, safe='')}"
                return {
                    "tag_name": f"v{js_version_match.group(1).strip()}",
                    "assets": [
                        {
                            "name": asset_name,
                            "browser_download_url": download_url,
                        }
                    ],
                }

        raise RuntimeError(
            "Nao consegui identificar o Tinfoil NRO mais recente na pagina oficial de downloads."
        )
