from __future__ import annotations

import io
import json
import stat
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

from switch_sd_card.ci_release import PackProfile, detect_critical_hos_mismatch, run_ci_release
from switch_sd_card.fs_utils import safe_extract
from switch_sd_card.generated import fetch_amiiboapi_payload
from switch_sd_card.hooks import (
    SECONDARY_SYSMODULE_TITLE_IDS,
    disable_sys_con_autoboot,
    flatten_sdout_and_disable_emuiibo_autoboot,
)
from switch_sd_card.http import UpstreamClient
from switch_sd_card.validator import validate_built_pack


class FakeStreamResponse(io.BytesIO):
    def __init__(self, data: bytes, headers: dict[str, str] | None = None) -> None:
        super().__init__(data)
        self.headers = headers or {}

    def __enter__(self) -> "FakeStreamResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()


def _make_valid_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


class AtomicDownloadAndZipSafetyTests(unittest.TestCase):
    def test_download_file_retries_truncated_content_length_and_writes_atomically(self) -> None:
        sleeps: list[float] = []
        client = UpstreamClient(token=None, max_retries=3, backoff_seconds=0.1, sleep_fn=sleeps.append)
        attempts = {"count": 0}
        full_payload = b"0123456789"

        def fake_urlopen(request, timeout=None):
            del request, timeout
            attempts["count"] += 1
            if attempts["count"] == 1:
                return FakeStreamResponse(b"0123", headers={"Content-Length": "10"})
            return FakeStreamResponse(full_payload, headers={"Content-Length": "10"})

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "payload.bin"
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                client.download_file("https://example.invalid/payload.bin", target)

            self.assertEqual(full_payload, target.read_bytes())
            self.assertEqual(2, attempts["count"])
            self.assertEqual([0.1], sleeps)
            self.assertFalse((Path(tmp) / ".payload.bin.part").exists())

    def test_download_file_retries_corrupt_zip_and_cleans_part_file_on_failure(self) -> None:
        sleeps: list[float] = []
        client = UpstreamClient(token=None, max_retries=2, backoff_seconds=0.1, sleep_fn=sleeps.append)
        valid_zip = _make_valid_zip_bytes({"hello.txt": b"world"})
        attempts = {"count": 0}

        def fake_urlopen(request, timeout=None):
            del request, timeout
            attempts["count"] += 1
            if attempts["count"] == 1:
                return FakeStreamResponse(b"not-a-valid-zip")
            return FakeStreamResponse(valid_zip)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "archive.zip"
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                client.download_file("https://example.invalid/archive.zip", target)

            self.assertEqual(valid_zip, target.read_bytes())
            self.assertEqual(2, attempts["count"])
            self.assertFalse((Path(tmp) / ".archive.zip.part").exists())

    def test_safe_extract_rejects_symlinks_in_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            zip_path = root / "evil.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                info = zipfile.ZipInfo("link_to_etc")
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(info, "/etc/passwd")

            with self.assertRaises(RuntimeError) as ctx:
                safe_extract(zip_path, root / "out")

            self.assertIn("Symlink", str(ctx.exception))

    def test_fetch_amiiboapi_payload_uses_upstream_client_with_retry_and_fallback(self) -> None:
        fake_client = mock.Mock(spec=UpstreamClient)
        fake_client.fetch_text.side_effect = [
            urllib.error.URLError("primary down"),
            json.dumps({"amiibo": []}),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            downloads = Path(tmp)
            payload, source_url, path = fetch_amiiboapi_payload(downloads, client=fake_client)

            self.assertEqual({"amiibo": []}, payload)
            self.assertIn("N3evin/AmiiboAPI", source_url)
            self.assertTrue(path.is_file())
            self.assertEqual(2, fake_client.fetch_text.call_count)


class SecondarySysmoduleAutobootTests(unittest.TestCase):
    def test_emuiibo_hook_flattens_sdout_and_removes_boot2_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tid_dir = root / "SdOut" / "atmosphere" / "contents" / "0100000000000352"
            (tid_dir / "flags").mkdir(parents=True)
            (tid_dir / "exefs.nsp").write_bytes(b"nsp")
            (tid_dir / "toolbox.json").write_text("{}", encoding="utf-8")
            (tid_dir / "flags" / "boot2.flag").touch()

            flatten_sdout_and_disable_emuiibo_autoboot(root, root / "emuiibo.zip")

            installed = root / "atmosphere" / "contents" / "0100000000000352"
            self.assertTrue((installed / "exefs.nsp").is_file())
            self.assertTrue((installed / "toolbox.json").is_file())
            self.assertFalse((installed / "flags" / "boot2.flag").exists())

    def test_sys_con_hook_removes_boot2_flag_keeping_sysmodule_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tid_dir = root / "atmosphere" / "contents" / "690000000000000D"
            (tid_dir / "flags").mkdir(parents=True)
            (tid_dir / "exefs.nsp").write_bytes(b"nsp")
            (tid_dir / "toolbox.json").write_text("{}", encoding="utf-8")
            (tid_dir / "flags" / "boot2.flag").touch()

            disable_sys_con_autoboot(root, root / "sys-con.zip")

            self.assertTrue((tid_dir / "exefs.nsp").is_file())
            self.assertTrue((tid_dir / "toolbox.json").is_file())
            self.assertFalse((tid_dir / "flags" / "boot2.flag").exists())

    def test_validator_rejects_secondary_sysmodule_with_boot2_flag_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {
                "payload.bin": b"hekate",
                "atmosphere/reboot_payload.bin": b"hekate",
                "bootloader/update.bin": b"hekate",
                "bootloader/hekate_ipl.ini": (
                    "[config]\nautoboot=1\nautoboot_list=0\nbootwait=3\nupdater2p=1\n\n"
                    "[Atmosphere sysNAND]\npkg3=atmosphere/package3\nemummc_force_disable=1\n"
                ).encode("utf-8"),
                "atmosphere/config/system_settings.ini": (
                    "[atmosphere]\ndmnt_cheats_enabled_by_default = u8!0x0\n"
                    "power_menu_reboot_function = str!payload\n[usb]\nusb30_force_enabled = u8!0x1\n"
                ).encode("utf-8"),
                "atmosphere/config/override_config.ini": b"[hbl_config]\n",
                "switch/.overlays/ovlmenu.ovl": b"ultrahand",
                "switch/aio-switch-updater/aio-switch-updater.nro": b"aio",
                "config/aio-switch-updater/custom_packs.json": b'{"ams":{"[PACK] A":"https://x/a.zip"},"misc":{}}',
                "kefir_like_manifest.txt": b"manifest",
                f"atmosphere/contents/{SECONDARY_SYSMODULE_TITLE_IDS[0]}/flags/boot2.flag": b"",
            }
            for rel, content in files.items():
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(content)

            with self.assertRaises(RuntimeError) as ctx:
                validate_built_pack(root)

            self.assertIn("boot2.flag", str(ctx.exception))


class CriticalHosMismatchGateTests(unittest.TestCase):
    def test_detect_critical_hos_mismatch_flags_lagging_hekate(self) -> None:
        profile = PackProfile(
            id="latest",
            release_tag="pack-latest",
            title="Switch SD Pack",
            atmosphere_version="",
            kefir_ref="807",
            zip_name="switch-sd-pack-latest.zip",
            aio_display_name="[PACK] Switch SD Latest",
        )
        reason = detect_critical_hos_mismatch(
            profile,
            {
                "Atmosphere-NX/Atmosphere": {"body": "* Basic support was added for 24.0.0."},
                "CTCaer/hekate": {"body": "### Latest HOS supported: 23.6.0"},
            },
        )
        self.assertIsNotNone(reason)
        self.assertIn("23.6.0", reason or "")
        self.assertIn("24.0.0", reason or "")

    def test_run_ci_release_blocks_publish_when_hekate_lags_and_block_misaligned_enabled(self) -> None:
        profile = PackProfile(
            id="latest",
            release_tag="pack-latest",
            title="Switch SD Pack",
            atmosphere_version="",
            kefir_ref="807",
            zip_name="switch-sd-pack-latest.zip",
            aio_display_name="[PACK] Switch SD Latest",
        )
        resolved = [
            {
                "name": "hekate + Nyx",
                "repo": "CTCaer/hekate",
                "tag": "v6.5.6",
                "asset_name": "hekate_ctcaer_6.5.6_Nyx_1.9.5.zip",
                "download_url": "https://example.invalid/hekate.zip",
            }
        ]
        metadata = {
            "Atmosphere-NX/Atmosphere": {"body": "* Basic support was added for 24.0.0."},
            "CTCaer/hekate": {"body": "### Latest HOS supported: 23.6.0"},
        }

        with tempfile.TemporaryDirectory() as tmp:
            gh_out = Path(tmp) / "github_output.txt"
            with mock.patch("switch_sd_card.ci_release.resolve_component_versions", return_value=(resolved, metadata)):
                with mock.patch("switch_sd_card.ci_release.build_pack") as mock_build:
                    outputs = run_ci_release(
                        profile=profile,
                        repo="arthur-madureira/switch-sd-card",
                        output_dir=Path(tmp) / "dist",
                        force=False,
                        block_misaligned=True,
                        github_output=gh_out,
                    )

            mock_build.assert_not_called()
            self.assertEqual("false", outputs["changed"])
            self.assertEqual("true", outputs["blocked"])
            self.assertIn("blocked=true", gh_out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
