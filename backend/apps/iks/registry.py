"""Literature-backed reporting catalogue. Edit catalogue.json and menu_text.py.

Documented use is not predictive accuracy or proof of local adoption.
All ChiShona translations are drafts pending knowledge-holder review.
"""
import json
from pathlib import Path

CATALOGUE = json.loads(Path(__file__).with_name("catalogue.json").read_text())
GROUPS = CATALOGUE["groups"]
MENU_INDICATORS = CATALOGUE["indicators"]
SEED_FIELDS = ("code", "category", "name_en", "name_sn", "meaning_en", "meaning_sn",
               "source_citation", "source_url", "translation_draft")
INDICATORS = [{k: row[k] for k in SEED_FIELDS} for row in MENU_INDICATORS]
LEGACY_CODES = ("river_muddy", "frogs_calling", "ants_moving", "hippos_leaving",
                "continuous_rain", "birds_leaving")
