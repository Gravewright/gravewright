"""Shared light vision is opt-in, validated and retained through native edits."""
from django.test import SimpleTestCase

from gravewright.maps.extra_objects import effect
from gravewright.maps.objects import light
from gravewright.maps.services import MapError


class LightVisionTests(SimpleTestCase):
    def test_legacy_sources_stay_visual_until_enabled(self):
        for clean, raw in [(light, {'x': 0, 'y': 0}),
                           (lambda data, previous=None: effect('shaders', data, previous), {'source': 'void main() {}'})]:
            with self.subTest(raw=raw):
                original = clean(raw)
                self.assertFalse(original['provides_vision'])
                enabled = clean({'provides_vision': True}, original)
                self.assertTrue(clean({'color': '#112233'}, enabled)['provides_vision'])
                self.assertFalse(clean({'provides_vision': False}, enabled)['provides_vision'])
                for value in ['true', 1, None, [], {}]:
                    with self.assertRaises(MapError):
                        clean({'provides_vision': value}, original)
