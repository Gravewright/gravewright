import test from 'node:test';
import assert from 'node:assert/strict';
import { resizeLight } from './light-resize.js';

test('outer radius preserves the bright/dim proportion in both directions', () => {
    const light = { bright_radius: 2, dim_radius: 4 };
    assert.deepEqual(resizeLight(light, 6), { bright_radius: 3, dim_radius: 6 });
    assert.deepEqual(resizeLight(light, 1), { bright_radius: .5, dim_radius: 1 });
    assert.deepEqual(light, { bright_radius: 2, dim_radius: 4 });
});
test('drag cannot accidentally enable unlimited range or exceed server limits', () => {
    assert.deepEqual(resizeLight({ bright_radius: 0, dim_radius: 4 }, 0), { bright_radius: 0, dim_radius: .1 });
    assert.deepEqual(resizeLight({ bright_radius: 4, dim_radius: 4 }, 900), { bright_radius: 200, dim_radius: 200 });
    assert.deepEqual(resizeLight({ bright_radius: 2, dim_radius: 4 }, 3.33333), { bright_radius: 1.67, dim_radius: 3.33 });
});
