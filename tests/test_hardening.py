from __future__ import annotations

import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from switch_sd_card.aio_listing import classify_components
from switch_sd_card.catalog import SUPPORTED_COMPONENTS
from switch_sd_card.http import UpstreamClient
from switch_sd_card.models import AssetSpec, RepoCopySpec
from switch_sd_card.validator import validate_built_pack


class FakeHTTPResponse(io.BytesIO):
    def __enter__(self) -> "FakeHTTPResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


class HttpRetryAndCommitShaTests(unittest.TestCase):
    def test_fetch_text_retries_transient_http_503_with_backoff(self) -> None:
        sleeps: list[float] = []
        client = UpstreamClient(token=None, max_retries=3, backoff_seconds=0.5, sleep_fn=sleeps.append)
        attempts = {"count": 0}

        def fake_urlopen(request, timeout=None):
            del request, timeout
            attempts["count"] += 1
            if attempts["count"] < 3:
                raise urllib.error.HTTPError(
                    url="https://example.invalid/test",
                    code=503,
                    msg="Service Unavailable",
                    hdrs=None,
                    fp=None,
                )
            return FakeHTTPResponse(b"ok-after-retry")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            body = client.fetch_text("https://example.invalid/test")

        self.assertEqual("ok-after-retry", body)
        self.assertEqual(3, attempts["count"])
        self.assertEqual([0.5, 1.0], sleeps)

    def test_fetch_text_does_not_retry_http_404(self) -> None:
        sleeps: list[float] = []
        client = UpstreamClient(token=None, max_retries=3, backoff_seconds=0.5, sleep_fn=sleeps.append)

        def fake_urlopen(request, timeout=None):
            del request, timeout
            raise urllib.error.HTTPError(
                url="https://example.invalid/missing",
                code=404,
                msg="Not Found",
                hdrs=None,
                fp=None,
            )

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                client.fetch_text("https://example.invalid/missing")

        self.assertEqual(404, ctx.exception.code)
        self.assertEqual([], sleeps)

    def test_resolve_git_commit_sha_fetches_and_caches(self) -> None:
        client = UpstreamClient(token=None)
        with mock.patch.object(client, "fetch_json", return_value={"sha": "abcdef1234567890"}) as mock_fetch:
            sha1 = client.resolve_git_commit_sha("rashevskyv/kefir", "master")
            sha2 = client.resolve_git_commit_sha("rashevskyv/kefir", "master")

        self.assertEqual("abcdef1234567890", sha1)
        self.assertEqual("abcdef1234567890", sha2)
        mock_fetch.assert_called_once_with("https://api.github.com/repos/rashevskyv/kefir/commits/master")


class AioListingClassificationTests(unittest.TestCase):
    def test_classify_components_skips_generated_and_repo_copy_specs(self) -> None:
        specs = (
            AssetSpec(
                repo="switch-sd-card/atmosphere-config",
                display_name="Configs geradas",
                generator="atmosphere_tuned_configs",
            ),
            AssetSpec(
                repo="rashevskyv/kefir",
                display_name="Linkalho",
                repo_copy_specs=(RepoCopySpec("switch/linkalho", "switch/linkalho", is_dir=True),),
            ),
            AssetSpec(
                repo="HamletDuFromage/aio-switch-updater",
                display_name="AIO-Switch-Updater",
                exact_name="aio-switch-updater.zip",
                extract=True,
            ),
        )
        fake_client = mock.Mock()
        fake_client.resolve_release.return_value = {
            "tag_name": "2.23.3",
            "assets": [
                {
                    "name": "aio-switch-updater.zip",
                    "browser_download_url": "https://example.invalid/aio-switch-updater.zip",
                }
            ],
        }

        builtin, misc, unsupported, misc_json = classify_components(specs, fake_client, nxlinks={})

        self.assertEqual([], builtin)
        self.assertEqual(1, len(misc))
        self.assertEqual("https://example.invalid/aio-switch-updater.zip", misc_json["AIO-Switch-Updater"])
        self.assertEqual(2, len(unsupported))
        fake_client.resolve_release.assert_called_once()


class PackValidatorTests(unittest.TestCase):
    def _write_valid_pack(self, root: Path) -> None:
        files = {
            "payload.bin": b"hekate-bin",
            "atmosphere/reboot_payload.bin": b"hekate-bin",
            "bootloader/update.bin": b"hekate-bin",
            "bootloader/hekate_ipl.ini": (
                "[config]\nautoboot=1\nautoboot_list=0\nbootwait=3\nupdater2p=1\n\n"
                "[Atmosphere sysNAND]\npkg3=atmosphere/package3\nemummc_force_disable=1\n"
            ).encode("utf-8"),
            "atmosphere/config/system_settings.ini": (
                "[atmosphere]\ndmnt_cheats_enabled_by_default = u8!0x0\n"
                "dmnt_always_save_cheat_toggles = u8!0x1\nfatal_auto_reboot_interval = u64!5000\n"
                "power_menu_reboot_function = str!payload\n\n[usb]\nusb30_force_enabled = u8!0x1\n"
            ).encode("utf-8"),
            "atmosphere/config/override_config.ini": b"[hbl_config]\noverride_any_app=true\n",
            "switch/.overlays/ovlmenu.ovl": b"ultrahand",
            "switch/aio-switch-updater/aio-switch-updater.nro": b"aio-nro",
            "config/aio-switch-updater/custom_packs.json": json.dumps(
                {"ams": {"[PACK] Switch SD Latest": "https://example.invalid/pack.zip"}, "misc": {}}
            ).encode("utf-8"),
            "kefir_like_manifest.txt": b"manifest",
        }
        for rel, content in files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

    def test_validate_built_pack_passes_for_valid_pack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_valid_pack(root)
            validate_built_pack(root)

    def test_validate_built_pack_fails_on_missing_file_or_kefir_branding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._write_valid_pack(root)
            (root / "switch/aio-switch-updater/aio-switch-updater.nro").unlink()
            hekate_path = root / "bootloader/hekate_ipl.ini"
            hekate_path.write_text(hekate_path.read_text(encoding="utf-8") + "logopath=bootloader/bootlogo_kefir.bmp\n", encoding="utf-8")

            with self.assertRaises(RuntimeError) as ctx:
                validate_built_pack(root)

            message = str(ctx.exception)
            self.assertIn("aio-switch-updater.nro", message)
            self.assertIn("bootlogo_kefir.bmp", message)

    def test_supported_components_include_aio_and_generated_hekate_and_aio_configs(self) -> None:
        repos = {spec.repo for spec in SUPPORTED_COMPONENTS}
        self.assertIn("HamletDuFromage/aio-switch-updater", repos)
        self.assertIn("switch-sd-card/aio-config", repos)
        self.assertIn("switch-sd-card/hekate-config", repos)


if __name__ == "__main__":
    unittest.main()
