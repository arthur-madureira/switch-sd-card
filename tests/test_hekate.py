from __future__ import annotations

import unittest

from switch_sd_card.hooks import configure_hekate_ipl_autoboot_sysnand, sanitize_hekate_ini


SAMPLE_HEKATE = """[config]
autoboot=1
autoboot_list=1
bootwait=3

[Atmosphere hekate]
pkg3=atmosphere/package3
kip1=atmosphere/kips/*
logopath=bootloader/bootlogo_kefir.bmp
memmode=1
{}

; [Atmosphere fuse]
; payload=bootloader/payloads/fusee.bin
; memmode=1
; {}

[Full Stock]
fss0=atmosphere/package3
emummc_force_disable=1
stock=1
{}
{   http://switch.customfw.xyz    }
"""


class HekateTransformTests(unittest.TestCase):
    def test_sanitize_removes_kefir_branding(self) -> None:
        sanitized = sanitize_hekate_ini(SAMPLE_HEKATE)
        self.assertNotIn("bootlogo_kefir.bmp", sanitized)
        self.assertNotIn("switch.customfw.xyz", sanitized)

    def test_configure_prefers_atmosphere_entry_with_boot_delay(self) -> None:
        configured = configure_hekate_ipl_autoboot_sysnand(SAMPLE_HEKATE)

        self.assertIn("autoboot=1", configured)
        self.assertIn("autoboot_list=0", configured)
        self.assertIn("bootwait=3", configured)
        self.assertIn("updater2p=1", configured)

        atmosphere_block_start = configured.index("[Atmosphere hekate]")
        fuse_comment_start = configured.index("; [Atmosphere fuse]")
        atmosphere_block = configured[atmosphere_block_start:fuse_comment_start]
        self.assertIn("emummc_force_disable=1", atmosphere_block)

    def test_configure_overrides_existing_updater2p_zero(self) -> None:
        raw = """[config]
autoboot=1
autoboot_list=1
bootwait=3
updater2p=0

[Atmosphere]
payload=bootloader/payloads/fusee.bin
"""
        configured = configure_hekate_ipl_autoboot_sysnand(raw)
        config_block = configured[: configured.index("[Atmosphere]")]
        self.assertIn("updater2p=1", config_block)
        self.assertNotIn("updater2p=0", config_block)
        self.assertEqual(1, config_block.count("updater2p="))


if __name__ == "__main__":
    unittest.main()
