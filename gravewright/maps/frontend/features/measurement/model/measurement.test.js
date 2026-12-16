import assert from 'node:assert/strict';
import { area, dragMeasure, measureHandles, resizeMeasure, measurePath, summary, unitsPerPixel } from './measurement.js';
const m = { id: 'a', kind: 'line', origin: { x: 0, y: 0 }, length: 70, width: 35, direction: 0, angle: 60, color: '#ffffff' };
assert.equal(unitsPerPixel(70, 5) * 140, 10);
assert.equal(unitsPerPixel(140, 5) * 140, 5);
assert.equal(summary(m, 5 / 70, 'ft'), '5 ft');
assert.equal(dragMeasure(m, { x: 30, y: 40 }).length, 50);
assert.equal(dragMeasure(m, { x: 70, y: 20 }, true).direction, 0);
const firstSegment = dragMeasure({ ...m, origin: { x: 100, y: 200 }, points: [{ x: 0, y: 0 }] }, { x: 170, y: 200 });
const route = dragMeasure(firstSegment, { x: 170, y: 270 });
assert.equal(route.length, 140);
assert.equal(summary(route, 5 / 70, 'ft'), '10 ft');
assert.equal(measurePath(route), 'M0 0L70 0L70 70');
assert.deepEqual(firstSegment.points, [{ x: 0, y: 0 }, { x: 70, y: 0 }]);
const constrainedRoute = dragMeasure(firstSegment, { x: 240, y: 220 }, true);
assert.ok(Math.abs(constrainedRoute.points.at(-1).y) < 1e-8);
const rect = dragMeasure({ ...m, kind: 'rect', origin: { x: 100, y: 100 } }, { x: 20, y: 40 });
assert.deepEqual(rect.origin, { x: 20, y: 40 });
assert.equal(area(rect), 4800);
const square = dragMeasure({ ...m, kind: 'rect' }, { x: 80, y: 40 }, true);
assert.equal(square.length, square.width);
assert.ok(Math.abs(area({ ...m, kind: 'circle', length: 10 }) - Math.PI * 100) < 1e-8);
assert.ok(Math.abs(area({ ...m, kind: 'cone', length: 10, angle: 90 }) - 100) < 1e-8);
for (const kind of ['line', 'circle', 'rect', 'cone', 'wide-cone']) {
    const shape = { ...m, kind };
    assert.ok(!measurePath(shape).includes('NaN'));
    assert.ok(Number.isFinite(area(shape)));
}
const wide = { ...m, kind: 'wide-cone', length: 90, width: 30 };
assert.ok(measurePath(wide).includes('A15 15'));
assert.ok(area(wide) > Math.PI * 225);
assert.ok(area(wide) < 90 * 30);

// Resizing a rotated rectangle uses its local axes and keeps its origin fixed.
const rotated = { ...m, kind: 'rect', direction: 90, origin: { x: 100, y: 100 } };
const resized = resizeMeasure(rotated, { x: 60, y: 180 });
assert.ok(Math.abs(resized.length - 80) < 1e-8);
assert.ok(Math.abs(resized.width - 40) < 1e-8);
assert.deepEqual(resized.origin, rotated.origin);
const constrained = resizeMeasure(rotated, { x: 60, y: 180 }, 'end', true);
assert.equal(constrained.length, constrained.width);

// A route endpoint changes only its final segment, even after rotating the route.
const movedRoute = resizeMeasure({ ...route, direction: 90 }, { x: 10, y: 270 });
assert.deepEqual(movedRoute.points.slice(0, -1), route.points.slice(0, -1));
assert.ok(Math.abs(movedRoute.length - 160) < 1e-8);
assert.equal(route.length, 140);

// Width and spread handles respect the same geometric limits as the form.
assert.equal(measureHandles(wide).length, 2);
assert.equal(resizeMeasure(wide, { x: 75, y: 30 }, 'width').width, 60);
assert.equal(resizeMeasure(wide, { x: 75, y: 500 }, 'width').width, wide.length * .98);
const longer = resizeMeasure(wide, { x: 180, y: 0 });
assert.equal(longer.width / longer.length, wide.width / wide.length);
assert.equal(resizeMeasure({ ...m, kind: 'cone' }, { x: 70, y: 70 }, 'spread').angle, 90);
assert.equal(resizeMeasure({ ...m, kind: 'cone' }, { x: 70, y: 0 }, 'spread').angle, 5);
assert.deepEqual(measureHandles({ ...m, kind: 'circle' }), [{ id: 'end', x: 70, y: 0 }]);
