import assert from 'node:assert/strict';
import { test } from 'node:test';
import { TokenArrows } from './token-arrows.js';

function fixture() {
    let id = 0, busy = false;
    const frames = new Map(), moves = [];
    const input = new TokenArrows(direction => {
        if (busy) return false;
        moves.push(direction);
    }, callback => { frames.set(++id, callback); return id; }, id => frames.delete(id));
    return { input, moves, busy(value) { busy = value; }, frame() {
        const callbacks = [...frames.values()];
        frames.clear();
        callbacks.forEach(callback => callback());
    } };
}

test('each pair of perpendicular arrows produces one diagonal step', () => {
    for (const [a, b, x, y] of [
        ['ArrowRight', 'ArrowUp', 1, -1], ['ArrowLeft', 'ArrowUp', -1, -1],
        ['ArrowRight', 'ArrowDown', 1, 1], ['ArrowLeft', 'ArrowDown', -1, 1],
    ]) {
        const f = fixture();
        f.input.press(a); f.input.press(b); f.frame();
        assert.deepEqual(f.moves, [{ x, y }]);
        f.input.press(b); f.frame();
        assert.deepEqual(f.moves.at(-1), { x, y });
    }
});

test('quick taps survive keyup before paint and opposite keys cancel', () => {
    const f = fixture();
    assert.equal(f.input.press('a'), false);
    f.input.press('ArrowRight'); f.input.release('ArrowRight'); f.frame();
    assert.deepEqual(f.moves, [{ x: 1, y: 0 }]);
    f.input.press('ArrowRight'); f.input.press('ArrowLeft'); f.frame();
    assert.equal(f.moves.length, 1);
    f.input.press('ArrowDown'); f.frame();
    assert.deepEqual(f.moves.at(-1), { x: 0, y: 1 });
});

test('a slow save buffers only one repeat and uses the remaining held keys', () => {
    const f = fixture();
    f.busy(true);
    f.input.press('ArrowRight'); f.input.press('ArrowUp'); f.frame();
    for (let i = 0; i < 10; i++) { f.input.press('ArrowUp'); f.frame(); }
    f.input.release('ArrowUp'); f.busy(false); f.input.resume(); f.frame();
    assert.deepEqual(f.moves, [{ x: 1, y: 0 }]);
    f.input.resume(); f.frame();
    assert.equal(f.moves.length, 1);
});

test('releasing all arrows discards a repeat waiting for a save', () => {
    const f = fixture();
    f.busy(true); f.input.press('ArrowRight'); f.input.press('ArrowUp'); f.frame();
    f.input.release('ArrowUp'); f.input.release('ArrowRight');
    f.busy(false); f.input.resume(); f.frame();
    assert.deepEqual(f.moves, []);
});

test('blur, tool change or disposal cancels frames and held directions', () => {
    const f = fixture();
    f.input.press('ArrowUp'); f.input.clear(); f.frame();
    assert.deepEqual(f.moves, []);
    f.input.press('ArrowRight'); f.frame();
    assert.deepEqual(f.moves, [{ x: 1, y: 0 }]);
    f.busy(true); f.input.press('ArrowRight'); f.frame(); f.input.clear();
    f.busy(false); f.input.resume(); f.frame();
    assert.equal(f.moves.length, 1);
});

test('releasing after save completion but before the next frame cancels the buffered repeat', () => {
    const f = fixture();
    f.busy(true); f.input.press('ArrowRight'); f.frame();
    f.busy(false); f.input.resume(); f.input.release('ArrowRight'); f.frame();
    assert.deepEqual(f.moves, []);
});
