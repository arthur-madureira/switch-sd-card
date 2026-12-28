from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from switch_sd_card.ci_release import (
    PackProfile,
    compute_versions_fingerprint,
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
)


class CiReleaseTests(unittest.TestCase):
    def test_load_profiles_reads_repo_pack_profiles(self) -> None:
        profiles = load_profiles(Path("pack_profiles.json"))
        ids = [profile.id for profile in profiles]
        self.assertIn("latest", ids)
        self.assertIn("ams-1.11.0", ids)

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

            with mock.patch("switch_sd_card.ci_release.resolve_component_versions", return_value=resolved):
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

    def test_run_ci_release_rebuilds_when_forced_even_if_fingerprint_matches(self) -> None:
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
            out_dir = tmp_path / "dist"
            gh_out = tmp_path / "github_output.txt"

            def fake_build(options, selected_specs, client=None, log=None):
                options.output_dir.mkdir(parents=True, exist_ok=True)
                (options.output_dir / "payload.bin").write_bytes(b"hekate")
                (options.output_dir / "kefir_like_manifest.txt").write_text("manifest", encoding="utf-8")
                return mock.Mock(
                    installed_items=[
                        InstalledItem(
                            name="hekate + Nyx",
                            repo="CTCaer/hekate",
                            tag="v6.5.6",
                            asset_name="hekate_ctcaer_6.5.6_Nyx_1.9.5.zip",
                            download_url="https://example.invalid/hekate-6.5.6.zip",
                        )
                    ]
                )

            with mock.patch("switch_sd_card.ci_release.resolve_component_versions", return_value=resolved):
                with mock.patch("switch_sd_card.ci_release.build_pack", side_effect=fake_build):
                    outputs = run_ci_release(
                        profile=SAMPLE_PROFILE,
                        repo="arthur-madureira/switch-sd-card",
                        output_dir=out_dir,
                        previous_versions_file=prev_file,
                        force=True,
                        github_output=gh_out,
                    )

            self.assertEqual("true", outputs["changed"])
            self.assertTrue((out_dir / SAMPLE_PROFILE.zip_name).is_file())
            self.assertTrue((out_dir / "aio-switch-updater-custom_packs.json").is_file())
            self.assertTrue((out_dir / "kefir_like_manifest.txt").is_file())
            self.assertTrue((out_dir / "versions.json").is_file())
            self.assertTrue((out_dir / "release_notes.md").is_file())
            self.assertFalse((out_dir / "pack").exists())
            self.assertIn("changed=true", gh_out.read_text(encoding="utf-8"))

    def test_render_release_notes_contains_markdown_table(self) -> None:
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
        )
        self.assertIn("| Componente | Origem | Versao / Tag | Asset |", notes)
        self.assertIn("| Atmosphere | `Atmosphere-NX/Atmosphere` | `1.11.0` | `atmosphere-1.11.0.zip` |", notes)
        self.assertIn("switch-sd-pack-ams-1.11.0.zip", notes)
        self.assertIn("aio-switch-updater-custom_packs.json", notes)


if __name__ == "__main__":
    unittest.main()
