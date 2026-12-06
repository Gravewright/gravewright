/** Export the native browser catalog for server-side MCP authoring. */
import { writeFileSync, readFileSync } from 'node:fs';
import { interactiveObjectPresets, createInteractiveObjectPreset } from '../gravewright/maps/static/gravewright_maps/builder/interactive-presets.js';
import { shaderPrompt } from '../gravewright/maps/frontend/features/effects/model/shader-prompt.js';
import { lightPresets, particlePresets, shaderPresets, createLight, createParticle, createShader } from '../gravewright/maps/frontend/native/builder-catalog.js';

const doorId = '00000000-0000-4000-8000-000000000001';
const journalId = '00000000-0000-4000-8000-000000000002';
const objects = interactiveObjectPresets.map(preset => ({ ...preset,
    ...createInteractiveObjectPreset(preset.id, {
        ...(preset.door ? { doorId } : {}),
        ...(preset.handout || preset.quest ? { journalId } : {}),
    }),
    ...(preset.door === 'optional' ? { unlinkedBlueprint: createInteractiveObjectPreset(preset.id).blueprint } : {}),
}));
const effects = {
    lights: lightPresets.map(row => ({ id: row.id, element: createLight(row.id) })),
    particles: particlePresets.map(row => ({ id: row.id, element: createParticle(row.id) })),
    shaders: shaderPresets.map(row => ({ id: row.id, element: createShader(row.id) })),
};
const output = JSON.stringify({ objects, effects, shaderPrompt }, null, 2) + '\n';
const target = new URL('../gravewright/maps/assistant_catalog.json', import.meta.url);
if (process.argv.includes('--check')) {
    if (readFileSync(target, 'utf8') !== output) throw new Error('Regenerate the assistant catalog with this script.');
} else writeFileSync(target, output);
