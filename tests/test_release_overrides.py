from __future__ import annotations

import unittest
from pathlib import Path

from switch_sd_card.builder import apply_release_overrides, resolve_selected_output_dir
from switch_sd_card.constants import ATMOSPHERE_REPO
from switch_sd_card.http import iter_release_tag_candidates
from switch_sd_card.models import AssetSpec, RepoCopySpec


class FakeClient:
    def __init__(self) -> None:
        self.seen_specs: list[AssetSpec] = []

    def resolve_release(self, spec: AssetSpec) -> dict[str, str]:
        self.seen_specs.append(spec)
        return {"tag_name": spec.release_tag or "v9.9.9"}


class ReleaseOverrideTests(unittest.TestCase):
    def test_apply_release_overrides_matches_repo(self) -> None:
        specs = [
            AssetSpec(
                repo=ATMOSPHERE_REPO,
                display_name="Atmosphere (substitui Kefirosphere)",
                extract=True,
            )
        ]

        updated = apply_release_overrides(specs, {ATMOSPHERE_REPO: "1.8.0"})

        self.assertEqual("1.8.0", updated[0].release_tag)

    def test_apply_release_overrides_matches_display_name(self) -> None:
        specs = [
            AssetSpec(
                repo=ATMOSPHERE_REPO,
                display_name="Atmosphere (substitui Kefirosphere)",
                extract=True,
            )
        ]

        updated = apply_release_overrides(specs, {"Atmosphere (substitui Kefirosphere)": "v1.8.0"})

        self.assertEqual("v1.8.0", updated[0].release_tag)

    def test_apply_release_overrides_rejects_custom_resolver(self) -> None:
        specs = [
            AssetSpec(
                repo="tinfoil.io/Download",
                display_name="Tinfoil",
                release_resolver="tinfoil_self_installer",
            )
        ]

        with self.assertRaisesRegex(RuntimeError, "nao aceita override de tag"):
            apply_release_overrides(specs, {"tinfoil.io/Download": "v1"})

    def test_apply_release_overrides_rejects_repo_copy_components(self) -> None:
        specs = [
            AssetSpec(
                repo="rashevskyv/kefir",
                display_name="Linkalho",
                repo_copy_specs=(RepoCopySpec("switch/linkalho", "switch/linkalho", is_dir=True),),
            )
        ]

        with self.assertRaisesRegex(RuntimeError, "nao aceita override de tag"):
            apply_release_overrides(specs, {"rashevskyv/kefir": "v1"})

    def test_apply_release_overrides_rejects_generated_components(self) -> None:
        specs = [
            AssetSpec(
                repo="amiiboapi.org",
                display_name="Biblioteca completa de amiibos para emuiibo",
                generator="amiiboapi_emuiibo_full_set",
            )
        ]

        with self.assertRaisesRegex(RuntimeError, "nao aceita override de tag"):
            apply_release_overrides(specs, {"amiiboapi.org": "v1"})

    def test_iter_release_tag_candidates_accepts_with_or_without_v(self) -> None:
        self.assertEqual(("1.8.0", "v1.8.0"), iter_release_tag_candidates("1.8.0"))
        self.assertEqual(("v1.8.0", "1.8.0"), iter_release_tag_candidates("v1.8.0"))

    def test_resolve_selected_output_dir_uses_overridden_atmosphere_release(self) -> None:
        client = FakeClient()
        selected_specs = [
            AssetSpec(
                repo=ATMOSPHERE_REPO,
                display_name="Atmosphere (substitui Kefirosphere)",
                extract=True,
            )
        ]

        output_dir = resolve_selected_output_dir(
            client,
            selected_specs,
            {ATMOSPHERE_REPO: "1.8.0"},
            base_dir=Path("C:/tmp"),
        )

        self.assertEqual("NSW-1.8.0", output_dir.name)
        self.assertEqual("1.8.0", client.seen_specs[0].release_tag)


if __name__ == "__main__":
    unittest.main()
