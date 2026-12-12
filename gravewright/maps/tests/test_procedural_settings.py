"""Type-specific procedural settings and persistent, visible background colors."""

from copy import deepcopy
import uuid

from django.test import SimpleTestCase

from gravewright.maps.dungeons import recipe, services
from gravewright.maps.services import MapError


def settings(**changes):
    return {"seed": "Procedural settings", "type": "dungeon", "columns": 36, "rows": 28,
            "cellSize": 32, "rooms": 7, **changes}


class ProceduralSettingsTests(SimpleTestCase):
    def test_background_is_optional_normalized_and_validated(self):
        self.assertIsNone(recipe.clean_recipe(settings())["backgroundColor"])
        self.assertEqual(recipe.clean_recipe(settings(backgroundColor="#A1B2C3"))["backgroundColor"], "#a1b2c3")
        for value in ("red", "#abc", "#12345678", "123456", "#000000\n", 0, False, [], {}):
            with self.subTest(value=value), self.assertRaisesMessage(MapError, "Choose a background color"):
                recipe.clean_recipe(settings(backgroundColor=value))
        stored = recipe.clean_recipe(settings(backgroundColor="#123456"))
        self.assertEqual(recipe.clean_recipe(stored, stored=True), stored)

    def test_small_world_needs_no_room_or_corridor_settings(self):
        raw = settings(type="world", columns=12, rows=12)
        del raw["rooms"]
        normalized = recipe.clean_recipe(raw)
        self.assertEqual(normalized["rooms"], 7)
        self.assertEqual(normalized["loops"], 0)
        self.assertFalse(normalized["doors"])
        parts, report = services.build(normalized, str(uuid.uuid4()), [], services.LABELS)
        self.assertTrue(parts["floors"])
        self.assertEqual(report["type"], "world")
        # Legacy explicit provinces stay valid without indoor room-density rules.
        self.assertEqual(recipe.clean_recipe({**raw, "rooms": 32})["rooms"], 32)
        with self.assertRaisesMessage(MapError, "rooms do not fit"):
            recipe.clean_recipe(settings(columns=12, rows=12))

    def test_background_changes_paint_without_moving_geometry(self):
        project = str(uuid.uuid4())
        for kind in ("dungeon", "forest", "world", "city"):
            with self.subTest(kind=kind):
                raw = settings(type=kind, columns=42, rows=34, lighting="none")
                original = services.build(recipe.clean_recipe(raw), project, [], services.LABELS)[0]
                custom = services.build(recipe.clean_recipe({**raw, "backgroundColor": "#c1b2a3"}),
                                        project, [], services.LABELS)[0]
                self.assertEqual(original["walls"], custom["walls"])
                self.assertEqual(original["rooms"], custom["rooms"])
                # Paint is the only emitted geometry field affected by a background override.
                before, after = deepcopy(original["floors"]), deepcopy(custom["floors"])
                for floors in (before, after):
                    for floor in floors:
                        floor.pop("paint", None)
                self.assertEqual(before, after)
                if kind == "world":
                    backgrounds = [floor for floor in custom["floors"] if floor["x"] == floor["y"] == 0
                                   and floor["width"] == 42 and floor["height"] == 34]
                    self.assertTrue(any(floor.get("paint", {}).get("color") == "#c1b2a3" for floor in backgrounds))
