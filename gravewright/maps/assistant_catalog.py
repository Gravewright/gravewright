"""Native browser presets exported by scripts/generate_assistant_catalog.mjs."""
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path

from . import blueprint_templates, services


@lru_cache(maxsize=1)
def catalog():
    return json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))


def smart_object(preset_id, *, linked=True):
    row = next((row for row in catalog()['objects'] if row['id'] == preset_id), None)
    if row is None:
        raise services.MapError('Choose an interactive object.', 'not_found')
    row = deepcopy(row)
    blueprint = row.pop('blueprint')
    unlinked = row.pop('unlinkedBlueprint', None)
    if not linked and unlinked is not None:
        blueprint = unlinked
    parameters = [{**option, 'id': f'parameter{index + 1}', 'label': '.'.join(map(str, option['path']))[:120]}
                  for index, option in enumerate(blueprint_templates.parameter_options(blueprint))]
    bindings = {}
    for parent, field, kind in blueprint_templates.resource_slots(blueprint):
        key = 'door' if kind == 'element' else 'journal'
        parent[field] = {'binding': key}
        bindings[key] = {'id': key, 'type': kind, 'label': key.title()}
    row['definition'] = blueprint_templates.clean_definition(
        {'version': 1, 'blueprint': blueprint, 'bindings': list(bindings.values()), 'parameters': parameters})
    if linked and unlinked is not None:
        row['withoutDoor'] = smart_object(preset_id, linked=False)['definition']
    return row


def creation_examples():
    """Minimal native element payloads; IDs/layer/coordinates are caller-owned."""
    return {
        'floors': {'assetId': None, 'x': 0, 'y': 0, 'width': 2, 'height': 2,
                   'paint': {'color': '#665544', 'opacity': 1}},
        'walls': {'assetId': None, 'x1': 1, 'y1': 1, 'x2': 3, 'y2': 1, 'thickness': .2},
        'doors': {'assetId': None, 'x1': 3, 'y1': 1, 'x2': 4, 'y2': 1, 'thickness': .2, 'state': 'closed'},
        'decorations': {'assetId': None, 'empty': True, 'lever': {'state': 'off'},
                        'x': 2, 'y': 2, 'width': 1, 'height': 1},
        'regions': {'name': 'Region', 'x': 0, 'y': 0, 'width': 2, 'height': 2, 'enabled': True},
        'lights': {'x': 3, 'y': 3, 'brightRadius': 2, 'dimRadius': 4, 'color': '#ffd8a8',
                   'intensity': .85, 'enabled': True, 'animation': 'torch'},
        'particles': {'x': 3, 'y': 3, 'kind': 'ember', 'scale': 3, 'density': .6, 'enabled': True},
        'shaders': {'x': 3, 'y': 3, 'name': 'Glow', 'radius': 3, 'enabled': True,
                    'source': 'void main() { float a = 0.35 * uIntensity; finalColor = vec4(uColor * a, a); }'},
    }
