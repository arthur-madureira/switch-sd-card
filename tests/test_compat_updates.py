from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from switch_sd_card.constants import kefir_archive_url, kefir_readme_url
from switch_sd_card.http import UpstreamClient
from switch_sd_card.installer import copy_repo_entry
from switch_sd_card.models import RepoCopySpec


class FakeSpaUpstreamClient(UpstreamClient):
    def __init__(self, responses: dict[str, str]) -> None:
        super().__init__(token=None)
        self._responses = responses

    def fetch_text(self, url: str) -> str:
        return self._responses[url]


class CompatUpdateTests(unittest.TestCase):
    def test_kefir_url_helpers_use_requested_ref(self) -> None:
        self.assertEqual(
            "https://raw.githubusercontent.com/rashevskyv/kefir/807/README.md",
            kefir_readme_url("807"),
        )
        self.assertEqual(
            "https://api.github.com/repos/rashevskyv/kefir/zipball/807",
            kefir_archive_url("807"),
        )

    def test_tinfoil_spa_resolver_reads_version_and_zip_from_js_bundle(self) -> None:
        html = (
            '<!doctype html><html><head>'
            '<script type="module" crossorigin src="/assets/index-BwiY7FS7.js"></script>'
            '</head><body><div id="root"></div></body></html>'
        )
        js = (
            'const v=`Tinfoil v20.0`;'
            'const oo=[[`Tinfoil 20.0 NRO (Self Installer)`,'
            '`Tinfoil Self Installer [050000BADDAD0000][20.0][v2].zip`]];'
        )
        client = FakeSpaUpstreamClient(
            {
                "https://tinfoil.io/Download": html,
                "https://tinfoil.io/assets/index-BwiY7FS7.js": js,
            }
        )

        release = client._resolve_tinfoil_self_installer_release()

        self.assertEqual("v20.0", release["tag_name"])
        self.assertEqual(1, len(release["assets"]))
        asset = release["assets"][0]
        self.assertEqual("Tinfoil Self Installer [050000BADDAD0000][20.0][v2].zip", asset["name"])
        self.assertEqual(
            "https://tinfoil.io/repo/Tinfoil%20Self%20Installer%20%5B050000BADDAD0000%5D%5B20.0%5D%5Bv2%5D.zip",
            asset["browser_download_url"],
        )

    def test_repo_copy_entry_respects_overwrite_existing_false_for_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src_root = root / "src"
            dst_root = root / "dst"
            (src_root / "config").mkdir(parents=True)
            (dst_root / "config").mkdir(parents=True)

            (src_root / "config" / "a.ini").write_text("old", encoding="utf-8")
            (dst_root / "config" / "a.ini").write_text("new", encoding="utf-8")
            (src_root / "config" / "b.ini").write_text("missing-src", encoding="utf-8")

            copy_repo_entry(
                src_root,
                dst_root,
                RepoCopySpec("config/a.ini", "config/a.ini", overwrite_existing=False),
            )
            copy_repo_entry(
                src_root,
                dst_root,
                RepoCopySpec("config/b.ini", "config/b.ini", overwrite_existing=False),
            )

            self.assertEqual("new", (dst_root / "config" / "a.ini").read_text(encoding="utf-8"))
            self.assertEqual("missing-src", (dst_root / "config" / "b.ini").read_text(encoding="utf-8"))

    def test_repo_copy_entry_respects_overwrite_existing_false_for_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src_root = root / "src"
            dst_root = root / "dst"
            (src_root / "config" / "sys-con" / "nested").mkdir(parents=True)
            (dst_root / "config" / "sys-con").mkdir(parents=True)

            (src_root / "config" / "sys-con" / "config.ini").write_text("old-v1", encoding="utf-8")
            (src_root / "config" / "sys-con" / "nested" / "extra.ini").write_text("extra", encoding="utf-8")
            (dst_root / "config" / "sys-con" / "config.ini").write_text("new-v2", encoding="utf-8")

            copy_repo_entry(
                src_root,
                dst_root,
                RepoCopySpec("config/sys-con", "config/sys-con", is_dir=True, overwrite_existing=False),
            )

            self.assertEqual("new-v2", (dst_root / "config" / "sys-con" / "config.ini").read_text(encoding="utf-8"))
            self.assertEqual(
                "extra",
                (dst_root / "config" / "sys-con" / "nested" / "extra.ini").read_text(encoding="utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
