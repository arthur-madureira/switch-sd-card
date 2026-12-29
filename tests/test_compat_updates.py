from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from switch_sd_card.catalog import KEFIR_SAFE_COPY_SPECS, SUPPORTED_COMPONENTS
from switch_sd_card.constants import kefir_archive_url, kefir_readme_url
from switch_sd_card.generated import generate_atmosphere_tuned_configs
from switch_sd_card.http import UpstreamClient
from switch_sd_card.installer import copy_repo_entry
from switch_sd_card.models import AssetSpec, RepoCopySpec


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

    def test_generate_atmosphere_tuned_configs_writes_expected_ini_files(self) -> None:
        spec = AssetSpec(
            repo="switch-sd-card/atmosphere-config",
            display_name="Configs ajustadas do Atmosphere",
            generator="atmosphere_tuned_configs",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item = generate_atmosphere_tuned_configs(root, root, spec)

            self.assertEqual("built-in", item.tag)
            sys_settings = (root / "atmosphere" / "config" / "system_settings.ini").read_text(encoding="utf-8")
            override_cfg = (root / "atmosphere" / "config" / "override_config.ini").read_text(encoding="utf-8")

            self.assertIn("dmnt_cheats_enabled_by_default = u8!0x0", sys_settings)
            self.assertIn("dmnt_always_save_cheat_toggles = u8!0x1", sys_settings)
            self.assertIn("fatal_auto_reboot_interval = u64!5000", sys_settings)
            self.assertIn("power_menu_reboot_function = str!payload", sys_settings)
            self.assertIn("enable_olsc_communication_block = u8!0x1", sys_settings)
            self.assertIn("[usb]", sys_settings)
            self.assertIn("usb30_force_enabled = u8!0x1", sys_settings)

            self.assertIn("program_id_0=010000000000100D", override_cfg)
            self.assertIn("override_key_0=R", override_cfg)
            self.assertIn("override_any_app=true", override_cfg)
            self.assertIn("override_any_app_key=R", override_cfg)

    def test_catalog_replaces_uberhand_with_ultrahand_and_adds_extras(self) -> None:
        repos = {spec.repo for spec in SUPPORTED_COMPONENTS}
        self.assertIn("ppkantorski/Ultrahand-Overlay", repos)
        self.assertIn("aoihera/NX-Activity-Log", repos)
        self.assertIn("switch-sd-card/atmosphere-config", repos)
        self.assertNotIn("efosamark/Uberhand-Overlay", repos)

        patch_spec = next(
            spec for spec in SUPPORTED_COMPONENTS if spec.display_name == "Patches exefs_patches extras (Kefir)"
        )
        self.assertEqual("master", patch_spec.release_tag)
        patch_dests = {rc.dest_rel for rc in patch_spec.repo_copy_specs}
        for folder in (
            "nfim_ctest",
            "SaltyNX_Fixes",
            "disable_ca_verification",
            "nim_browser_check",
            "disable_remap_dialog",
            "capsrv_debug",
            "vi_debug",
            "am_dev_function",
        ):
            self.assertIn(f"atmosphere/exefs_patches/{folder}", patch_dests)

        safe_dests = {rc.dest_rel for rc in KEFIR_SAFE_COPY_SPECS}
        self.assertNotIn("config/uberhand/config.ini", safe_dests)
        self.assertNotIn("bootloader/hekate_ipl.ini", safe_dests)

    def test_generate_hekate_ipl_config_writes_clean_pkg3_entries(self) -> None:
        from switch_sd_card.generated import generate_hekate_ipl_config

        spec = AssetSpec(
            repo="switch-sd-card/hekate-config",
            display_name="Configuracao do Hekate (hekate_ipl.ini)",
            generator="hekate_ipl_config",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item = generate_hekate_ipl_config(root, root, spec)
            self.assertEqual("built-in", item.tag)
            hekate_ini = (root / "bootloader" / "hekate_ipl.ini").read_text(encoding="utf-8")

            self.assertIn("autoboot=1", hekate_ini)
            self.assertIn("autoboot_list=0", hekate_ini)
            self.assertIn("bootwait=3", hekate_ini)
            self.assertIn("updater2p=1", hekate_ini)
            self.assertIn("[Atmosphere sysNAND]", hekate_ini)
            self.assertIn("pkg3=atmosphere/package3", hekate_ini)
            self.assertIn("emummc_force_disable=1", hekate_ini)
            self.assertIn("[Atmosphere emuMMC]", hekate_ini)
            self.assertIn("emummcforce=1", hekate_ini)
            self.assertIn("[Stock sysNAND]", hekate_ini)
            self.assertNotIn("bootlogo_kefir.bmp", hekate_ini)
            self.assertNotIn("payload=bootloader/payloads/fusee.bin", hekate_ini)

    def test_generate_aio_custom_packs_config_writes_pack_profiles(self) -> None:
        import json
        from switch_sd_card.generated import generate_aio_custom_packs_config

        spec = AssetSpec(
            repo="switch-sd-card/aio-config",
            display_name="Config do AIO-Switch-Updater (custom_packs.json)",
            generator="aio_custom_packs_config",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            item = generate_aio_custom_packs_config(root, root, spec)
            self.assertEqual("built-in", item.tag)
            cfg_path = root / "config" / "aio-switch-updater" / "custom_packs.json"
            payload = json.loads(cfg_path.read_text(encoding="utf-8"))

            self.assertIn("[PACK] Switch SD Latest", payload["ams"])
            self.assertIn("[PACK] Switch SD AMS 1.11.0 (22.0.0)", payload["ams"])
            self.assertTrue(
                payload["ams"]["[PACK] Switch SD Latest"].endswith("/releases/download/pack-latest/switch-sd-pack-latest.zip")
            )


if __name__ == "__main__":
    unittest.main()
