import test from 'node:test';
import assert from 'node:assert/strict';
import { connectionCapacity, controlsFor, fieldError, generationError, isIncluded, isOptional, missingArt, previewSummary, quantityOptions, recipeMaterials, restoredSettings, slotsFor } from './dungeon-generator.js';

test('quantity choices include one room and clamp restored or resized maps to server capacity', () => {
    assert.deepEqual(quantityOptions(1, 3, 5), { values: [1, 2, 3], selected: 3 });
    assert.equal(quantityOptions(1, 32, 2).selected, 2, 'Growing maps preserve a valid selection.');
    assert.equal(quantityOptions(1, 1, 8).selected, 1);
    assert.equal(quantityOptions(1, 3, NaN).selected, 1);
    for (const invalid of [0, 33, NaN, 2.5]) assert.throws(() => quantityOptions(1, invalid, 1), /Invalid map capacity/);
});

test('extra connections never exceed the remaining edges after connecting the rooms', () => {
    assert.deepEqual([1, 2, 3, 4, 5, 6, 32].map(count => connectionCapacity(count)), [0, 0, 0, 1, 3, 6, 8]);
    assert.equal(connectionCapacity(1, 'labyrinth'), 8, 'Maze loops depend on the cell graph rather than plazas.');
    assert.deepEqual(quantityOptions(0, connectionCapacity(1), 2), { values: [0], selected: 0 });
});

test('each type and variant lists its own slots', () => {
    assert.deepEqual(slotsFor('forest', 'temperate').filter(slot => ['tree', 'log', 'reed', 'slope'].includes(slot)),
        ['tree', 'slope', 'log', 'reed']);
    assert.ok(!slotsFor('dungeon', 'classic').includes('water'), 'Only sewers use the dungeon liquid.');
    assert.ok(slotsFor('dungeon', 'sewer').includes('water'));
    assert.ok(!slotsFor('city', 'medieval').includes('ship') && slotsFor('city', 'port').includes('ship'));
});

test('objects start unchecked, surfaces start checked and only the base slot has no checkbox', () => {
    assert.equal(isIncluded('tree', {}), false);
    assert.equal(isIncluded('water', {}), true);
    assert.equal(isIncluded('tree', { tree: true }), true);
    assert.equal(isOptional('forest', 'tree'), true);
    assert.equal(isOptional('forest', 'thicket'), true);
    assert.equal(isOptional('forest', 'ground'), false);
    assert.equal(isOptional('city', 'water'), true, 'A port may omit water.');
});

test('unchecked features are omitted and lose their art; checked objects need art', () => {
    const theme = { tree: { family: 'Oaks' }, rock: { assetId: 'a' }, water: { assetId: 'w' } };
    const included = { tree: true, rock: false, water: false };
    const { theme: sent, omit } = recipeMaterials('forest', 'temperate', theme, included);
    assert.deepEqual(sent.tree, { family: 'Oaks' });
    assert.equal(sent.rock, null);
    assert.equal(sent.water, null);
    assert.ok(omit.includes('rock') && omit.includes('water') && omit.includes('log'), omit);
    assert.ok(!omit.includes('tree') && !omit.includes('ground') && !omit.includes('thicket'), omit);
    assert.equal(missingArt('forest', 'temperate', theme, included), undefined);
    assert.equal(missingArt('forest', 'temperate', theme, { ...included, log: true }), 'log');
});


test('every surface except the base is optional', () => {
    for (const [type, variant, base] of [['dungeon', 'classic', 'floor'], ['ruins', 'overgrown', 'ground'],
        ['forest', 'temperate', 'ground'], ['city', 'port', 'ground'], ['world', 'continent', 'ground']]) {
        for (const slot of slotsFor(type, variant)) assert.equal(isOptional(type, slot), slot !== base, `${type}.${slot}`);
        const included = Object.fromEntries(slotsFor(type, variant).map(slot => [slot, false]));
        const { omit } = recipeMaterials(type, variant, {}, included);
        assert.deepEqual(slotsFor(type, variant).filter(slot => !omit.includes(slot)), [base]);
    }
});

const translate = (source, values = {}) => source.replace(/\{(\w+)\}/g, (_, name) => values[name]);

test('world controls exclude rooms and corridors while other maps name their own features', () => {
    const world = controlsFor('world');
    for (const name of ['rooms', 'loops', 'doors', 'traps', 'lighting', 'entrance']) assert.equal(world[name], false, name);
    assert.equal(controlsFor('forest').roomLabel, 'Clearings');
    assert.equal(controlsFor('forest').loopLabel, 'Extra paths');
    assert.equal(controlsFor('cave').roomLabel, 'Caverns');
    assert.equal(controlsFor('city').roomLabel, 'Major buildings');
    assert.equal(controlsFor('city').loops, false);
    assert.equal(controlsFor('dungeon').doors, true);
});

test('validation gives an actionable field and range while ignoring disabled controls', () => {
    const control = { type: 'number', min: '12', max: '200', validity: { valid: false, rangeUnderflow: true } };
    assert.equal(fieldError(control, 'Width (cells)', translate), 'Width (cells): enter a whole number from 12 to 200.');
    assert.equal(fieldError({ ...control, disabled: true }, 'Width (cells)', translate), '');
    assert.equal(fieldError({ validity: { valid: false, valueMissing: true } }, 'Seed', translate), 'Fill in Seed.');
});

test('world preview never describes provinces as rooms or roads as corridors', () => {
    const report = { type: 'world', columns: 60, rows: 45, rooms: 7, connections: 6, doors: 0 };
    assert.equal(previewSummary(report, translate), 'World map preview: 60 × 45 cells.');
    assert.equal(previewSummary({ ...report, type: 'forest' }, translate), 'Map preview: 7 clearings and 6 paths.');
    assert.equal(previewSummary({ ...report, type: 'dungeon' }, translate), 'Map preview: 7 rooms, 6 connections, 0 doors.');
});

test('generation failures preserve server advice and explain connection failures', () => {
    assert.equal(generationError(new Error('Use fewer rooms or a larger map.'), translate),
        'Could not generate the map: Use fewer rooms or a larger map.');
    assert.equal(generationError(new TypeError('Failed to fetch'), translate),
        'Could not reach the server. Check your connection and try generating the map again.');
});

test('legacy recipes reopen without requiring images for formerly implicit objects', () => {
    for (const omit of [undefined, []]) {
        const saved = { type: 'forest', variant: 'temperate', omit, theme: { tree: { family: 'Oaks' } }, backgroundColor: '#24314a' };
        const restored = restoredSettings(saved);
        assert.equal(restored.included.tree, true);
        assert.equal(restored.included.rock, false);
        assert.equal(restored.included.water, true);
        assert.equal(restored.backgroundColor, '#24314a');
        assert.equal(missingArt(restored.type, restored.variant, restored.theme, restored.included), undefined);
        assert.equal(saved.included, undefined, 'Restoring settings must not modify the saved document.');
    }
    const restored = restoredSettings({ type: 'forest', variant: 'temperate', omit: ['tree', 'water'],
        theme: { tree: { assetId: 'tree' } } });
    assert.equal(restored.included.tree, false, 'An explicitly omitted object stays omitted even with art.');
    assert.equal(restored.included.water, false);
    assert.deepEqual(restoredSettings(), {});
});
