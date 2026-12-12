import test from 'node:test';
import assert from 'node:assert/strict';
import { GlGeometrySystem } from '../../gravewright/maps/static/gravewright_maps/vendor/pixi.js';

// Exercise the actual shipped renderer. A zero-length batch after a nonempty
// batch must not become a full-buffer draw at that nonzero offset.
for (const indexed of [false, true]) {
  for (const instances of [1, 3]) {
    test(`Pixi preserves zero draw counts (indexed=${indexed}, instances=${instances})`, () => {
      const calls = [];
      const gl = { UNSIGNED_SHORT: 5123, UNSIGNED_INT: 5125 };
      for (const name of ['drawElements', 'drawElementsInstanced', 'drawArrays', 'drawArraysInstanced']) {
        gl[name] = (...args) => calls.push({ name, args });
      }
      const system = {
        _renderer: { gl },
        _activeGeometry: {
          topology: 'triangle-list', instanceCount: instances, vertexCount: 6,
          ...(indexed ? { indexBuffer: { data: new Uint16Array(6) } } : {}),
        },
      };
      const draw = (size, start) => GlGeometrySystem.prototype.draw.call(system, 'triangle-list', size, start);
      draw(0, 3);
      draw(3, 3);
      draw(undefined, 0);
      const name = (indexed ? 'drawElements' : 'drawArrays') + (instances === 1 ? '' : 'Instanced');
      assert.deepEqual(calls.map(c => c.name), [name, name, name]);
      const countIndex = indexed ? 1 : 2;
      assert.deepEqual(calls.map(c => c.args[countIndex]), [0, 3, 6]);
      assert.equal(calls[0].args[indexed ? 3 : 1], indexed ? 6 : 3);
      if (instances !== 1) assert.equal(calls[0].args.at(-1), instances);
    });
  }
}
