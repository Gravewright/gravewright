import test from 'node:test';
import assert from 'node:assert/strict';
import { wallController } from './walls.js';

const settle = () => new Promise(resolve => setImmediate(resolve));
function fixture(t, onCommand = () => ({})) {
    const previous = { window: globalThis.window, Element: globalThis.Element };
    globalThis.window = new EventTarget();
    globalThis.Element = class extends EventTarget {
        getBoundingClientRect() { return { left: 0, top: 0 }; }
        setPointerCapture() { this.captured = true; }
        hasPointerCapture() { return this.captured; }
        releasePointerCapture() { this.captured = false; }
        closest() { return null; }
    };
    const element = new Element(), calls = [], asked = [];
    const walls = [
        { id: 'a', kind: 'wall', x1: 20, y1: 20, x2: 120, y2: 20 },
        { id: 'b', kind: 'wall', x1: 120, y1: 20, x2: 120, y2: 120 },
        { id: 'c', kind: 'door', x1: 200, y1: 20, x2: 260, y2: 20 },
    ];
    const controller = wallController(element, { props: { gm: true, tool: 'select', state: { walls },
        viewport: { x: 0, y: 0, scale: 1 }, cell: 10 },
        command: async (...args) => { calls.push(args); return onCommand(...args); }, read: async () => ({ walls }),
        emit(name, state) { if (name === 'changed') controller.update({ state }); }, repaint() {},
        confirm(count, remove) { asked.push(count); void remove(); } });
    function pointer(type, x, y, extra = {}) {
        const event = new Event(type, { cancelable: true });
        Object.assign(event, { clientX: x, clientY: y, pointerId: 1, button: 0, ...extra });
        element.dispatchEvent(event);
    }
    function key(key, extra = {}) {
        const event = new Event('keydown', { cancelable: true }); Object.assign(event, { key, ...extra });
        window.dispatchEvent(event);
    }
    t.after(() => { controller.destroy(); Object.assign(globalThis, previous); });
    return { controller, calls, asked, walls, pointer, key };
}

test('node dragging previews and saves joined endpoints, leaving opposite nodes fixed', async t => {
    const f = fixture(t);
    f.pointer('pointerdown', 120, 20);
    f.pointer('pointermove', 150, 40);
    assert.deepEqual(f.controller.view.rendered.map(w => [w.x1, w.y1, w.x2, w.y2]),
        [[20,20,150,40], [150,40,120,120], [200,20,260,20]]);
    f.pointer('pointerup', 150, 40);
    f.pointer('pointermove', 180, 60);
    assert.equal(f.controller.view.rendered[0].x2, 150, 'save preview does not follow the hovering cursor');
    await settle();
    assert.deepEqual(f.calls, [['walls', 'move-node', { from_x:120, from_y:20, to_x:150, to_y:40 }]]);
    assert.equal(f.walls[0].x2, 120, 'input state is immutable');
});

test('dragging the segment body only selects; Delete asks before removing it', async t => {
    const f = fixture(t);
    f.pointer('pointerdown', 70, 20); f.pointer('pointermove', 90, 60); f.pointer('pointerup', 90, 60);
    await settle();
    assert.deepEqual(f.calls, []);
    assert.deepEqual(f.controller.view.selected, ['a']);
    assert.deepEqual(f.controller.view.rendered, f.walls);
    f.key('Delete'); await settle();
    assert.deepEqual(f.asked, [1]);
    assert.deepEqual(f.calls, [['wall-selection', 'delete', { wall_ids: ['a'] }]]);
    assert.equal(f.controller.view.clearConfirm, false);
});

test('Shift detaches one endpoint; Escape cancels edits; doors delete directly too', async t => {
    const f = fixture(t);
    f.pointer('pointerdown', 120, 20, { shiftKey: true }); f.pointer('pointermove', 150, 40);
    assert.deepEqual(f.controller.view.rendered[0], f.walls[0]);
    assert.equal(f.controller.view.rendered[1].x1, 150);
    f.pointer('pointerup', 150, 40); await settle();
    assert.deepEqual(f.calls[0], ['walls','move-endpoint',{wall_id:'b',endpoint:1,to_x:150,to_y:40}]);
    f.pointer('pointerdown', 20, 20); f.pointer('pointermove', 40, 40); f.key('Escape'); f.pointer('pointerup', 40, 40);
    assert.equal(f.calls.length, 1);
    assert.deepEqual(f.controller.view.rendered, f.walls);
    f.pointer('pointerdown', 230, 20); f.pointer('pointerup', 230, 20); f.key('Backspace'); await settle();
    assert.deepEqual(f.calls[1], ['wall-selection','delete',{wall_ids:['c']}]);
});

test('release coordinates and zoom determine the final node position, even without a move event', async t => {
    const f = fixture(t);
    f.controller.update({ viewport: { x: 30, y: 10, scale: 2 } });
    f.pointer('pointerdown', 70, 50); f.pointer('pointerup', 90, 70); await settle();
    assert.deepEqual(f.calls[0], ['walls','move-node',{from_x:20,from_y:20,to_x:30,to_y:30}]);
    f.key('a', { ctrlKey: true });
    assert.deepEqual(f.controller.view.selected, ['a','b','c']);
    f.controller.update({ tool: 'managed' }); f.key('Delete'); await settle();
    assert.deepEqual(f.controller.view.selected, []);
    assert.equal(f.calls.length, 1);
});

test('bulk Delete sends bounded batches containing exactly the selected walls and doors', async t => {
    const f = fixture(t, (_area, _action, data) => {
        assert.ok(data.wall_ids.length <= 500, 'server selection limit');
        return {};
    });
    for (let i = 3; i < 1201; i++) f.walls.push({ ...f.walls[i % 3], id: String(i) });
    f.key('a', { ctrlKey: true }); f.key('Delete'); await settle();
    assert.deepEqual(f.calls.map(call => call[2].wall_ids.length), [500,500,201]);
    assert.deepEqual(f.calls.flatMap(call => call[2].wall_ids), f.walls.map(w => w.id));
    assert.ok(f.calls.every(([area, action]) => area === 'wall-selection' && action === 'delete'));
    assert.deepEqual(f.controller.view.selected, []);
    assert.equal(f.controller.view.clearConfirm, false);
});

test('a later bulk failure stops deletion, refreshes and keeps only remaining objects selected', async t => {
    const failure = new Error('Scene object not found.');
    const f = fixture(t, (_area, _action, data) => {
        if (f.calls.length === 2) throw failure;
        for (const id of data.wall_ids) f.walls.splice(f.walls.findIndex(w => w.id === id), 1);
        return {};
    });
    for (let i = 3; i < 1201; i++) f.walls.push({ ...f.walls[i % 3], id: String(i) });
    f.key('a', { ctrlKey: true }); f.key('Backspace'); await settle();
    assert.equal(f.calls.length, 2);
    assert.equal(f.walls.length, 701);
    assert.deepEqual(f.controller.view.selected, f.walls.map(w => w.id));
    assert.equal(f.controller.view.error, failure.message);
    assert.equal(f.controller.view.busy, false);
});

test('right-click ends a manual chain even during its save, without deleting completed segments', async t => {
    const f = fixture(t, (_area, action, data) => {
        assert.equal(action, 'create');
        const wall = { id: 'manual', ...data };
        f.walls.push(wall);
        return { wall };
    });
    f.controller.update({ tool: 'wall' });
    f.pointer('pointerdown', 20, 180); f.pointer('pointerup', 20, 180);
    f.pointer('pointerdown', 100, 180); f.pointer('pointerup', 100, 180);
    f.pointer('pointerdown', 70, 20, { button: 2 });
    f.pointer('contextmenu', 70, 20, { button: 2 });
    f.pointer('pointerup', 70, 20, { button: 2 });
    await settle();
    assert.equal(f.calls.length, 1);
    assert.equal(f.walls.at(-1).id, 'manual');
    assert.equal(f.controller.view.start, undefined);
    assert.equal(f.controller.view.context, undefined);
    f.pointer('pointerdown', 200, 180); f.pointer('pointerup', 200, 180);
    assert.deepEqual(f.controller.view.start, { x: 200, y: 180 });
    assert.equal(f.calls.length, 1, 'a new click starts a fresh chain');
    // Some browsers emit only contextmenu for a secondary button chord.
    f.pointer('contextmenu', 220, 180, { button: 2 });
    assert.equal(f.controller.view.start, undefined);
    f.pointer('pointerdown', 70, 20, { button: 2 });
    f.pointer('contextmenu', 70, 20, { button: 2 });
    assert.equal(f.controller.view.context.wall.id, 'a', 'idle context actions remain available');
});
