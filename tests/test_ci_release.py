from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from switch_sd_card.ci_release import (
    PackProfile,
    build_compatibility_info,
    build_dynamic_release_title,
    compute_component_changes,
    compute_versions_fingerprint,
    extract_atmosphere_bundled_versions,
    extract_max_hos_from_atmosphere_notes,
    extract_max_hos_from_hekate_notes,
    extract_max_hos_from_mission_control_notes,
    extract_nyx_version,
    load_profiles,
    render_release_notes,
    run_ci_release,
)
from switch_sd_card.models import InstalledItem


SAMPLE_PROFILE = PackProfile(
    id="ams-1.11.0",
    release_tag="pack-ams-1.11.0",
    title="Switch SD Pack (HOS 22.0.0 / Atmosphere 1.11.0)",
    atmosphere_version="1.11.0",
    kefir_ref="807",
    zip_name="switch-sd-pack-ams-1.11.0.zip",
    aio_display_name="[PACK] Switch SD AMS 1.11.0 (22.0.0)",
    hos_supported="22.0.0",
    compatibility_notes=("Perfil fixado no Atmosphere 1.11.0 para consoles em HOS 22.0.0.",),
)


class CiReleaseTests(unittest.TestCase):
    def test_load_profiles_reads_repo_pack_profiles(self) -> None:
        profiles = load_profiles(Path("pack_profiles.json"))
        ids = [profile.id for profile in profiles]
        self.assertIn("latest", ids)
        self.assertIn("ams-1.11.0", ids)
        ams_profile = next(p for p in profiles if p.id == "ams-1.11.0")
        self.assertEqual("22.0.0", ams_profile.hos_supported)
        self.assertTrue(len(ams_profile.compatibility_notes) > 0)

    def test_extract_hos_versions_from_upstream_release_notes(self) -> None:
        self.assertEqual(
            "23.6.0",
            extract_max_hos_from_atmosphere_notes(
                "* Basic support was added for 23.6.0.\n* Support was added for 23.0.0."
            ),
        )
        self.assertEqual(
            "22.0.0",
            extract_max_hos_from_atmosphere_notes("* Support was added for 22.0.0."),
        )
        self.assertEqual(
            "23.6.0",
            extract_max_hos_from_hekate_notes("### Latest HOS supported: 23.6.0\n- **HOS 23.5.0 support**"),
        )
        self.assertEqual(
            "23.6.0",
            extract_max_hos_from_mission_control_notes("Added full support for firmware 23.6.0"),
        )

    def test_extract_bundled_component_versions(self) -> None:
        self.assertEqual(
            ("2.4.5", "3.6.1"),
            extract_atmosphere_bundled_versions("atmosphere-1.12.3-master-5a18bc2f0+hbl-2.4.5+hbmenu-3.6.1.zip"),
        )
        self.assertEqual("1.9.5", extract_nyx_version("hekate_ctcaer_6.5.6_Nyx_1.9.5.zip"))

    def test_build_compatibility_info_aligned_and_warning(self) -> None:
        installed = [
            InstalledItem(
                name="Atmosphere",
                repo="Atmosphere-NX/Atmosphere",
                tag="1.12.3",
                asset_name="atmosphere-1.12.3-master-abc+hbl-2.4.5+hbmenu-3.6.1.zip",
                download_url="https://example.invalid/ams.zip",
            ),
            InstalledItem(
                name="hekate + Nyx",
                repo="CTCaer/hekate",
                tag="v6.5.6",
                asset_name="hekate_ctcaer_6.5.6_Nyx_1.9.5.zip",
                download_url="https://example.invalid/hekate.zip",
            ),
            InstalledItem(
                name="Mission Control",
                repo="ndeadly/MissionControl",
                tag="v0.16.2",
                asset_name="MissionControl-0.16.2.zip",
                download_url="https://example.invalid/mc.zip",
            ),
            InstalledItem(
                name="DBI (DBIPatcher)",
                repo="rashevskyv/DBIPatcher",
                tag="921",
                asset_name="DBI.nro",
                download_url="https://example.invalid/DBI.nro",
            ),
        ]

        aligned = build_compatibility_info(
            SAMPLE_PROFILE,
            {
                "Atmosphere-NX/Atmosphere": {"body": "* Basic support was added for 23.6.0."},
                "CTCaer/hekate": {"body": "### Latest HOS supported: 23.6.0"},
                "ndeadly/MissionControl": {"body": "Added full support for firmware 23.6.0"},
            },
            installed,
        )
        self.assertEqual("23.6.0", aligned["hos_supported"])
        self.assertEqual([], aligned["alignment_warnings"])
        self.assertEqual(
            "Switch SD Pack — HOS ate 23.6.0 (AMS 1.12.3 / hekate v6.5.6)",
            build_dynamic_release_title(SAMPLE_PROFILE, aligned),
        )

        lagging = build_compatibility_info(
            SAMPLE_PROFILE,
            {
                "Atmosphere-NX/Atmosphere": {"body": "* Basic support was added for 23.6.0."},
                "CTCaer/hekate": {"body": "### Latest HOS supported: 23.5.0"},
                "ndeadly/MissionControl": {"body": "Added full support for firmware 23.0.1"},
            },
            installed,
        )
        self.assertEqual(2, len(lagging["alignment_warnings"]))

    def test_compute_component_changes(self) -> None:
        previous = [
            {"repo": "CTCaer/hekate", "name": "hekate + Nyx", "tag": "v6.5.2"},
            {"repo": "old/tool", "name": "Old Tool", "tag": "1.0.0"},
            {"repo": "suchmememanyskill/TegraExplorer", "name": "TegraExplorer", "tag": "4.2.0"},
        ]
        current = [
            InstalledItem("hekate + Nyx", "CTCaer/hekate", "v6.5.6", "h.zip", "https://example.invalid/h"),
            InstalledItem("TegraExplorer", "suchmememanyskill/TegraExplorer", "4.2.0", "t.bin", "https://example.invalid/t"),
            InstalledItem("Sphaira", "ITotalJustice/sphaira", "1.1.6", "s.zip", "https://example.invalid/s"),
        ]
        changes = compute_component_changes(previous, current)
        self.assertEqual(
            [
                {"status": "updated", "name": "hekate + Nyx", "repo": "CTCaer/hekate", "old_tag": "v6.5.2", "new_tag": "v6.5.6"},
                {"status": "added", "name": "Sphaira", "repo": "ITotalJustice/sphaira", "old_tag": "", "new_tag": "1.1.6"},
                {"status": "removed", "name": "Old Tool", "repo": "old/tool", "old_tag": "1.0.0", "new_tag": ""},
            ],
            changes,
        )

    def test_compute_versions_fingerprint_is_deterministic_and_sensitive(self) -> None:
        items_a = [
            {
                "name": "hekate + Nyx",
                "repo": "CTCaer/hekate",
                "tag": "v6.5.6",
                "asset_name": "hekate_ctcaer_6.5.6_Nyx_1.9.5.zip",
                "download_url": "https://example.invalid/hekate-6.5.6.zip",
            },
            {
                "name": "DBI (DBIPatcher)",
                "repo": "rashevskyv/DBIPatcher",
                "tag": "921",
                "asset_name": "DBI.nro",
                "download_url": "https://example.invalid/DBI.nro",
            },
        ]
        items_b = list(reversed(items_a))
        items_updated = [
            items_a[0],
            {**items_a[1], "tag": "922"},
        ]

        fp_a = compute_versions_fingerprint(SAMPLE_PROFILE, items_a)
        fp_b = compute_versions_fingerprint(SAMPLE_PROFILE, items_b)
        fp_updated = compute_versions_fingerprint(SAMPLE_PROFILE, items_updated)

        self.assertEqual(fp_a, fp_b)
        self.assertNotEqual(fp_a, fp_updated)

    def test_run_ci_release_skips_when_fingerprint_matches(self) -> None:
        resolved = [
            {
                "name": "hekate + Nyx",
                "repo": "CTCaer/hekate",
                "tag": "v6.5.6",
                "asset_name": "hekate_ctcaer_6.5.6_Nyx_1.9.5.zip",
                "download_url": "https://example.invalid/hekate-6.5.6.zip",
            }
        ]
        expected_fp = compute_versions_fingerprint(SAMPLE_PROFILE, resolved)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            prev_file = tmp_path / "prev-versions.json"
            prev_file.write_text(json.dumps({"fingerprint": expected_fp}), encoding="utf-8")
            gh_out = tmp_path / "github_output.txt"

            with mock.patch("switch_sd_card.ci_release.resolve_component_versions", return_value=(resolved, {})):
                with mock.patch("switch_sd_card.ci_release.build_pack") as mock_build:
                    outputs = run_ci_release(
                        profile=SAMPLE_PROFILE,
                        repo="arthur-madureira/switch-sd-card",
                        output_dir=tmp_path / "dist",
                        previous_versions_file=prev_file,
                        force=False,
                        github_output=gh_out,
                    )

            mock_build.assert_not_called()
            self.assertEqual("false", outputs["changed"])
            self.assertIn("changed=false", gh_out.read_text(encoding="utf-8"))

    def test_run_ci_release_rebuilds_when_forced_and_writes_compatibility(self) -> None:
        resolved = [
            {
                "name": "hekate + Nyx",
                "repo": "CTCaer/hekate",
                "tag": "v6.5.6",
                "asset_name": "hekate_ctcaer_6.5.6_Nyx_1.9.5.zip",
                "download_url": "https://example.invalid/hekate-6.5.6.zip",
            }
        ]
        metadata = {
            "Atmosphere-NX/Atmosphere": {"body": "* Support was added for 22.0.0."},
            "CTCaer/hekate": {"body": "### Latest HOS supported: 23.6.0"},
        }
        expected_fp = compute_versions_fingerprint(SAMPLE_PROFILE, resolved)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            prev_file = tmp_path / "prev-versions.json"
            prev_file.write_text(
                json.dumps(
                    {
                        "fingerprint": expected_fp,
                        "items": [{"repo": "CTCaer/hekate", "name": "hekate + Nyx", "tag": "v6.5.2"}],
                    }
                ),
                encoding="utf-8",
            )
            out_dir = tmp_path / "dist"
            gh_out = tmp_path / "github_output.txt"

            def fake_build(options, selected_specs, client=None, log=None):
                options.output_dir.mkdir(parents=True, exist_ok=True)
                (options.output_dir / "payload.bin").write_bytes(b"hekate")
                (options.output_dir / "kefir_like_manifest.txt").write_text("manifest", encoding="utf-8")
                return mock.Mock(
                    installed_items=[
                        InstalledItem(
                            name="Atmosphere (substitui Kefirosphere)",
                            repo="Atmosphere-NX/Atmosphere",
                            tag="1.11.0",
                            asset_name="atmosphere-1.11.0-master-abc+hbl-2.4.5+hbmenu-3.6.1.zip",
                            download_url="https://example.invalid/ams.zip",
                        ),
                        InstalledItem(
                            name="hekate + Nyx",
                            repo="CTCaer/hekate",
                            tag="v6.5.6",
                            asset_name="hekate_ctcaer_6.5.6_Nyx_1.9.5.zip",
                            download_url="https://example.invalid/hekate-6.5.6.zip",
                        ),
                    ]
                )

            with mock.patch("switch_sd_card.ci_release.resolve_component_versions", return_value=(resolved, metadata)):
                with mock.patch("switch_sd_card.ci_release.build_pack", side_effect=fake_build):
                    with mock.patch("switch_sd_card.ci_release.validate_built_pack"):
                        outputs = run_ci_release(
                            profile=SAMPLE_PROFILE,
                            repo="arthur-madureira/switch-sd-card",
                            output_dir=out_dir,
                            previous_versions_file=prev_file,
                            force=True,
                            github_output=gh_out,
                        )

            self.assertEqual("true", outputs["changed"])
            self.assertEqual(
                "Switch SD Pack — HOS ate 22.0.0 (AMS 1.11.0 / hekate v6.5.6)",
                outputs["release_title"],
            )
            versions_data = json.loads((out_dir / "versions.json").read_text(encoding="utf-8"))
            self.assertEqual("22.0.0", versions_data["compatibility"]["hos_supported"])
            notes_text = (out_dir / "release_notes.md").read_text(encoding="utf-8")
            self.assertIn("### Compatibilidade", notes_text)
            self.assertIn("### Alteracoes desde a release anterior", notes_text)
            self.assertIn("`v6.5.2` -> `v6.5.6`", notes_text)
            self.assertFalse((out_dir / "pack").exists())
            self.assertIn("changed=true", gh_out.read_text(encoding="utf-8"))

    def test_render_release_notes_contains_compatibility_and_table(self) -> None:
        compat = {
            "hos_supported": "22.0.0",
            "atmosphere_version": "1.11.0",
            "atmosphere_hos": "22.0.0",
            "hbl_version": "2.4.5",
            "hbmenu_version": "3.6.1",
            "hekate_version": "v6.5.6",
            "nyx_version": "1.9.5",
            "hekate_hos": "23.6.0",
            "mission_control_version": "v0.16.2",
            "mission_control_hos": "23.6.0",
            "sys_patch_version": "v1.6.3.1",
            "ultrahand_version": "v2.6.5",
            "nx_ovlloader_version": "v2.0.4",
            "ovl_sysmodules_version": "v1.5.3",
            "dbi_version": "921",
            "sphaira_version": "1.1.6",
            "sys_con_version": "2.1.3",
            "nx_activity_log_version": "1.1.0",
            "kefir_ref": "807",
            "alignment_warnings": [],
            "notes": ["Perfil fixado no Atmosphere 1.11.0."],
        }
        notes = render_release_notes(
            profile=SAMPLE_PROFILE,
            repo="arthur-madureira/switch-sd-card",
            installed_items=[
                InstalledItem(
                    name="Atmosphere",
                    repo="Atmosphere-NX/Atmosphere",
                    tag="1.11.0",
                    asset_name="atmosphere-1.11.0.zip",
                    download_url="https://example.invalid/ams.zip",
                )
            ],
            built_at_utc="2026-12-27T06:00:00Z",
            file_count=123,
            zip_size_bytes=50 * 1024 * 1024,
            compatibility=compat,
        )
        self.assertIn("### Compatibilidade", notes)
        self.assertIn("Ultrahand v2.6.5", notes)
        self.assertIn("NX-Activity-Log 1.1.0", notes)
        self.assertIn("override_config.ini", notes)
        self.assertIn("updater2p=1", notes)
        self.assertIn("USB 3.0", notes)
        self.assertIn("Todos os componentes criticos alinhados para **HOS ate `22.0.0`**.", notes)
        self.assertIn("Perfil fixado no Atmosphere 1.11.0.", notes)
        self.assertIn("| Componente | Origem | Versao / Tag | Asset |", notes)
        self.assertIn("| Atmosphere | `Atmosphere-NX/Atmosphere` | `1.11.0` | `atmosphere-1.11.0.zip` |", notes)

    def test_compute_versions_fingerprint_changes_when_builtin_system_settings_change(self) -> None:
        resolved = [
            {
                "name": "Configs ajustadas do Atmosphere",
                "repo": "switch-sd-card/atmosphere-config",
                "tag": "built-in",
                "asset_name": "system_settings.ini + override_config.ini",
                "download_url": "local://atmosphere_tuned_configs",
            }
        ]
        fp_before = compute_versions_fingerprint(SAMPLE_PROFILE, resolved)
        with mock.patch("switch_sd_card.ci_release.ATMOSPHERE_SYSTEM_SETTINGS_INI", "[atmosphere]\nchanged = u8!0x1\n"):
            fp_after = compute_versions_fingerprint(SAMPLE_PROFILE, resolved)
        self.assertNotEqual(fp_before, fp_after)

    def test_compute_versions_fingerprint_changes_when_repo_copy_commit_sha_changes(self) -> None:
        item_v1 = [
            {
                "name": "Patches exefs_patches extras (Kefir)",
                "repo": "rashevskyv/kefir",
                "tag": "master",
                "commit_sha": "1111111111111111",
                "asset_name": "kefir-master.zip",
                "download_url": "https://api.github.com/repos/rashevskyv/kefir/zipball/master",
            }
        ]
        item_v2 = [{**item_v1[0], "commit_sha": "2222222222222222"}]
        self.assertNotEqual(
            compute_versions_fingerprint(SAMPLE_PROFILE, item_v1),
            compute_versions_fingerprint(SAMPLE_PROFILE, item_v2),
        )

    def test_resolve_component_versions_records_commit_sha_for_repo_copy_specs(self) -> None:
        from switch_sd_card.ci_release import resolve_component_versions
        from switch_sd_card.models import AssetSpec, RepoCopySpec

        spec = AssetSpec(
            repo="rashevskyv/kefir",
            display_name="Patches exefs_patches extras (Kefir)",
            release_tag="master",
            repo_copy_specs=(RepoCopySpec("atmosphere/exefs_patches/nfim_ctest", "atmosphere/exefs_patches/nfim_ctest", is_dir=True),),
        )
        fake_client = mock.Mock()
        fake_client.resolve_git_commit_sha.return_value = "deadbeefcafebabe"
        resolved, _ = resolve_component_versions([spec], SAMPLE_PROFILE, fake_client)

        self.assertEqual(1, len(resolved))
        self.assertEqual("deadbeefcafebabe", resolved[0]["commit_sha"])
        fake_client.resolve_git_commit_sha.assert_called_once_with("rashevskyv/kefir", "master")

    def test_run_ci_release_writes_sha256sums_and_runs_validator(self) -> None:
        resolved = [
            {
                "name": "hekate + Nyx",
                "repo": "CTCaer/hekate",
                "tag": "v6.5.6",
                "asset_name": "hekate_ctcaer_6.5.6_Nyx_1.9.5.zip",
                "download_url": "https://example.invalid/hekate-6.5.6.zip",
            }
        ]
        metadata = {"Atmosphere-NX/Atmosphere": {"body": "* Support was added for 22.0.0."}}

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            out_dir = tmp_path / "dist"

            def fake_build(options, selected_specs, client=None, log=None):
                options.output_dir.mkdir(parents=True, exist_ok=True)
                (options.output_dir / "payload.bin").write_bytes(b"hekate")
                (options.output_dir / "kefir_like_manifest.txt").write_text("manifest", encoding="utf-8")
                return mock.Mock(
                    installed_items=[
                        InstalledItem(
                            name="Atmosphere (substitui Kefirosphere)",
                            repo="Atmosphere-NX/Atmosphere",
                            tag="1.11.0",
                            asset_name="atmosphere-1.11.0-master-abc+hbl-2.4.5+hbmenu-3.6.1.zip",
                            download_url="https://example.invalid/ams.zip",
                        )
                    ]
                )

            with mock.patch("switch_sd_card.ci_release.resolve_component_versions", return_value=(resolved, metadata)):
                with mock.patch("switch_sd_card.ci_release.build_pack", side_effect=fake_build):
                    with mock.patch("switch_sd_card.ci_release.validate_built_pack") as mock_validate:
                        outputs = run_ci_release(
                            profile=SAMPLE_PROFILE,
                            repo="arthur-madureira/switch-sd-card",
                            output_dir=out_dir,
                            force=True,
                        )

            mock_validate.assert_called_once()
            checksums_path = Path(outputs["checksums_path"])
            self.assertTrue(checksums_path.is_file())
            checksums_text = checksums_path.read_text(encoding="utf-8")
            self.assertIn(SAMPLE_PROFILE.zip_name, checksums_text)
            self.assertIn("versions.json", checksums_text)
            self.assertIn("SHA256SUMS.txt", (out_dir / "release_notes.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
