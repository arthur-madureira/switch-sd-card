from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from switch_sd_card.generated import parse_amiibo_id, parse_amiiboapi_payload, write_emuiibo_catalog


class AmiiboGenerationTests(unittest.TestCase):
    def test_parse_amiibo_id_matches_emuiigen_logic(self) -> None:
        parsed = parse_amiibo_id("0x0438000103000502")

        self.assertEqual(
            {
                "game_character_id": 0x3804,
                "character_variant": 0x00,
                "figure_type": 0x01,
                "model_number": 0x0300,
                "series": 0x05,
            },
            parsed,
        )

    def test_parse_amiiboapi_payload_from_official_schema(self) -> None:
        payload = {
            "amiibo": [
                {
                    "head": "00000000",
                    "tail": "00000002",
                    "name": "Mario",
                    "amiiboSeries": "Super Smash Bros.",
                    "character": "Mario",
                    "image": "https://example.invalid/mario.png",
                }
            ]
        }

        entries = parse_amiiboapi_payload(payload)

        self.assertEqual(1, len(entries))
        self.assertEqual("Mario", entries[0].name)
        self.assertEqual("Super Smash Bros.", entries[0].series_name)
        self.assertEqual(0, entries[0].amiibo_id["game_character_id"])

    def test_parse_amiiboapi_payload_from_fallback_schema(self) -> None:
        payload = {
            "amiibos": {
                "0x0438000103000502": {
                    "name": "Sandy",
                    "release": {
                        "na": "2016-12-02",
                    },
                }
            },
            "amiibo_series": {
                "0x05": "Animal Crossing",
            },
        }

        entries = parse_amiiboapi_payload(payload)

        self.assertEqual(1, len(entries))
        self.assertEqual("Sandy", entries[0].name)
        self.assertEqual("Animal Crossing", entries[0].series_name)
        self.assertEqual(0x3804, entries[0].amiibo_id["game_character_id"])

    def test_write_emuiibo_catalog_creates_expected_files(self) -> None:
        payload = {
            "amiibo": [
                {
                    "head": "00000000",
                    "tail": "00000002",
                    "name": "Mario",
                    "amiiboSeries": "Super Smash Bros.",
                    "character": "Mario",
                    "image": "https://example.invalid/mario.png",
                }
            ]
        }
        entries = parse_amiiboapi_payload(payload)

        with tempfile.TemporaryDirectory() as temp_dir:
            output_dir = Path(temp_dir)
            written_count = write_emuiibo_catalog(output_dir, entries, current_date=date(2026, 4, 4))

            self.assertEqual(1, written_count)

            amiibo_dir = output_dir / "emuiibo" / "amiibo" / "Super Smash Bros." / "Mario [0000000000000002]"
            self.assertTrue((amiibo_dir / "amiibo.flag").exists())
            self.assertTrue((amiibo_dir / "amiibo.json").exists())
            self.assertTrue((amiibo_dir / "areas.json").exists())

            amiibo_json = json.loads((amiibo_dir / "amiibo.json").read_text(encoding="utf-8"))
            self.assertEqual("Mario", amiibo_json["name"])
            self.assertEqual({"y": 2026, "m": 4, "d": 4}, amiibo_json["first_write_date"])
            self.assertEqual(10, len(amiibo_json["uuid"]))


if __name__ == "__main__":
    unittest.main()
