import test from 'node:test';
import assert from 'node:assert/strict';
import { isIncluded, isOptional, missingArt, recipeMaterials, slotsFor } from './dungeon-generator.js';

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
