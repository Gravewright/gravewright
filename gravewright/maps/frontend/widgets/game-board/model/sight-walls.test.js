import test from 'node:test';
import assert from 'node:assert/strict';
import { closesView } from './sight-walls.js';

const wall = { id: 'w', kind: 'wall', door_state: 'closed', x1: 0, y1: 0, x2: 10, y2: 0 };
const door = { ...wall, id: 'd', kind: 'door', x1: 20, x2: 30 };
const open = { ...door, door_state: 'open' }, unseen = { ...door, kind: 'wall' };

test('only a new obstacle closes the view', () => {
    assert.equal(closesView([wall, open], [wall, door]), true);
    assert.equal(closesView([wall], [wall, { ...wall, id: 'new', y1: 5 }]), true);
    assert.equal(closesView([wall, door], [wall, open]), false);
    assert.equal(closesView([wall, door], [wall]), false);
});

test('a door entering or leaving sight does not close the view', () => {
    assert.equal(closesView([wall, open], [wall, unseen]), false);
    assert.equal(closesView([wall, unseen], [wall, open]), false);
    assert.equal(closesView([wall, unseen], [wall, door]), false);
});
