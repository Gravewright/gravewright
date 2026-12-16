import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createDoorVisibility } from './door-visibility.js';

const door = { kind: 'door', x1: 100, y1: -20, x2: 100, y2: 20, door_state: 'closed' };
const source = { x: 0, y: 0, radius: 150 };
const state = (walls = [door], fog = {}) => ({ walls, lighting: { mode: 'manual' }, fog: { enabled: false, ops: [], ...fog } });

test('requires a current sight source, including in a fully revealed scene; GM is exempt', () => {
  const visible = createDoorVisibility();
  assert.equal(visible(door, state(), [], 50, false), false);
  assert.equal(visible(door, state(), [], 50, true), true);
  assert.equal(visible(door, state(), [source], 50, false), true);
  assert.equal(visible(door, state(), [{ ...source, radius: 90 }], 50, false), false);
  assert.equal(visible(door, state(), [{ ...source, radius: 0 }], 50, false), true);
});

test('shared light sight reveals handles only while enabled, emitting and unoccluded', () => {
  const visible = createDoorVisibility();
  const light = { x: 0, y: 0, bright_radius: 2, dim_radius: 3, provides_vision: true, enabled: true, intensity: 1 };
  const snapshot = { ...state(), lights: [light] };
  assert.equal(visible(door, snapshot, [], 50, false), true);
  for (const patch of [{ provides_vision: false }, { enabled: false }, { intensity: 0 }]) {
    assert.equal(visible(door, { ...snapshot, lights: [{ ...light, ...patch }] }, [], 50, false), false);
  }
  const wall = { x1: 50, x2: 50, y1: -50, y2: 50, vision_behavior: 'pass', light_behavior: 'block' };
  assert.equal(visible(door, { ...snapshot, walls: [door, wall] }, [], 50, false), false);
});

test('closed and locked doors reveal their near face, but intervening walls block them', () => {
  const visible = createDoorVisibility();
  const wall = { x1: 50, x2: 50, y1: -50, y2: 50 };
  for (const door_state of ['open', 'closed', 'locked']) {
    const target = { ...door, door_state };
    assert.equal(visible(target, state([target]), [source], 50, false), true);
    assert.equal(visible(target, state([target, wall]), [source], 50, false), false);
    assert.equal(visible(target, state([target, { ...wall, vision_behavior: 'pass' }]), [source], 50, false), true);
  }
  assert.equal(visible(door, state([door, { ...wall, door_state: 'open' }]), [source], 50, false), true);
  assert.equal(visible(door, state([door, { ...wall, vertical_top: 2 }]), [{ ...source, elevation: 3 }], 50, false), true);
  assert.equal(visible({ ...door, vertical_bottom: 2 }, state(), [source], 50, false), false);
});

test('movement, multiple observers and directional vision do not retain old visibility', () => {
  const visible = createDoorVisibility(), snapshot = state();
  assert.equal(visible(door, snapshot, [source], 50, false), true);
  assert.equal(visible(door, snapshot, [{ ...source, x: -100 }], 50, false), false);
  assert.equal(visible(door, snapshot, [{ ...source, x: -100 }, source], 50, false), true);
  assert.equal(visible(door, snapshot, [{ ...source, angle: 90, rotation: 180 }], 50, false), false);
  assert.equal(visible(door, snapshot, [], 50, false), false);
});

test('manual fog reveal/hide order applies to handles as well as map pixels', () => {
  const visible = createDoorVisibility();
  for (const op of [
    { shape: 'circle', geom: { center_x_cells: 2, center_y_cells: 0, radius_cells: 1 } },
    { shape: 'square', geom: { center_x_cells: 2, center_y_cells: 0, size_cells: 2 } },
    { shape: 'polygon', geom: { points_cells: [[1,-1],[3,-1],[3,1],[1,1]] } },
  ]) {
    const fog = { enabled: true, baseline: 'hide_all', ops: [] };
    assert.equal(visible(door, state([door], fog), [source], 50, false), false);
    fog.ops.push({ ...op, mode: 'reveal' });
    assert.equal(visible(door, state([door], fog), [source], 50, false), true);
    fog.ops.push({ ...op, mode: 'hide' });
    assert.equal(visible(door, state([door], fog), [source], 50, false), false);
  }
});
