import { test } from 'node:test';
import assert from 'node:assert/strict';
import { hit, translated, path, arrowHead, bounds, rotatedBounds, textLayout, textFontFamily } from './drawing.js';
const row = { id: 'a', kind: 'line', audience: 'campaign', points: [{ x: 0, y: 0 }, { x: 100, y: 100 }], color: '#ffffff', fill: 'none', width: 2, opacity: 1, fontSize: 21, text: '' };
test('selection hits the stroke, not the empty bounding box', () => { assert.equal(hit(row, { x: 50, y: 50 }, 3), true); assert.equal(hit(row, { x: 90, y: 10 }, 3), false); });
test('unfilled forms keep their interior selectable only after filling', () => { const rect = { ...row, kind: 'rect' }; assert.equal(hit(rect, { x: 50, y: 50 }, 3), false); assert.equal(hit({ ...rect, fill: '#ffffff' }, { x: 50, y: 50 }, 3), true); });
test('moving keeps source geometry immutable and preserves style', () => { const next = translated(row, 15, -10); assert.deepEqual(next.points, [{ x: 15, y: -10 }, { x: 115, y: 90 }]); assert.equal(row.points[0].x, 0); assert.equal(next.width, 2); });
test('arrowheads and reversed ellipses produce finite geometry', () => { assert.equal(arrowHead(row).length, 2); assert.ok(!path({ ...row, kind: 'ellipse', points: [{ x: 100, y: 100 }, { x: 0, y: 0 }] }).includes('NaN')); });

const text = { ...row, kind: 'text', points: [{ x: 10, y: 20 }], fontSize: 20, text: 'First\n\nLast' };
test('multiline text keeps blank lines and hit geometry covers the last line', () => {
    const layout = textLayout(text);
    assert.deepEqual(layout.lines, ['First', '', 'Last']);
    assert.equal(layout.height, 78);
    assert.equal(hit(text, { x: 25, y: 90 }, 0), true);
    assert.equal(hit(text, { x: 25, y: 110 }, 0), false);
    assert.equal(bounds(text).height, 82);
});
test('fixed text width wraps words and oversized tokens without losing authored characters', () => {
    const wrapped = textLayout({ ...text, text: 'one two abcdefgh', textWidth: 60 });
    assert.deepEqual(wrapped.lines, ['one ', 'two ', 'abcde', 'fgh']);
    assert.equal(wrapped.lines.join(''), 'one two abcdefgh');
    assert.equal(wrapped.width, 60);
    assert.ok(wrapped.lineWidths.every(width => width <= 60));
});
test('width smaller than a glyph terminates and retains Unicode code points', () => {
    const wrapped = textLayout({ ...text, text: '😀中a', textWidth: 1 });
    assert.deepEqual(wrapped.lines, ['😀', '中', 'a']);
    assert.equal(wrapped.height, 78);
});
test('legacy text uses auto width and safe font defaults', () => {
    const layout = textLayout({ ...text, text: 'abcd' });
    assert.deepEqual(layout.lines, ['abcd']);
    assert.equal(layout.width, 48);
    assert.equal(textFontFamily({ fontFamily: 'url(https://untrusted.invalid/font)' }), 'sans-serif');
    assert.equal(textFontFamily({ fontFamily: 'monospace' }), 'monospace');
});
test('rotated multiline text hit tests and marquee bounds share the top-left pivot', () => {
    const rotated = { ...text, rotation: 90 };
    assert.equal(hit(rotated, { x: -60, y: 35 }, 0), true);
    assert.equal(hit(rotated, { x: 25, y: 90 }, 0), false);
    const box = rotatedBounds(rotated), flat = bounds(rotated);
    assert.ok(Math.abs(box.width - flat.height) < 1e-9);
    assert.ok(Math.abs(box.height - flat.width) < 1e-9);
    assert.ok(box.x < rotated.points[0].x);
});
test('text outline expands selection without brush width changing text geometry', () => {
    const plain = bounds(text), outlined = bounds({ ...text, textOutline: '#000000', textOutlineWidth: 8 });
    assert.equal(outlined.width, plain.width + 8);
    assert.equal(outlined.height, plain.height + 8);
    assert.deepEqual(bounds({ ...text, width: 64 }), plain);
});
