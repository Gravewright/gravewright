import test from 'node:test';
import assert from 'node:assert/strict';
import { createLayerController } from './layer-controller.js';
import { newDocument } from './model.js';
import { applyBuilderLimits } from './limits.js';

// Only the controller's update path needs these element operations.
function element() {
    const controls = new Map();
    return { value: 'Layer name', dataset: {}, children: [],
        setAttribute() {}, querySelectorAll: () => [],
        querySelector(selector) {
            if (!controls.has(selector)) controls.set(selector, element());
            return controls.get(selector);
        } };
}

test('layer controls use installation limits and the numeric object total', () => {
    const abort = new AbortController();
    try {
        const document = newDocument(), root = element();
        document.layers = Array.from({ length: 32 }, (_, index) => ({ id: `layer-${index}`, name: 'Layer', visible: true, locked: false }));
        document.decorations = Array.from({ length: 1001 }, (_, index) => ({ id: `object-${index}`, layerId: 'layer-0' }));
        root.querySelector('[data-builder-layer-list]').children = document.layers.map(layer => {
            const row = element(); row.dataset.builderProjectLayer = layer.id; return row;
        });
        const first = root.querySelector('[data-builder-layer-list]').children[0];
        const state = { document, activeLayer: 'layer-0', preview: false, selections: [] };
        const controller = createLayerController({ root, state, t: text => text, signal: abort.signal,
            library: {}, selection: {}, isBusy: () => false });
        applyBuilderLimits({ maxLayers: 64, maxObjects: 4000 });
        controller.updateLayerControls();
        assert.equal(root.querySelector('[data-builder-layer-add]').disabled, false);
        assert.equal(first.querySelector('[data-builder-layer-copy]').disabled, false);
        applyBuilderLimits({ maxLayers: 64, maxObjects: 2000 });
        controller.updateLayerControls();
        assert.equal(root.querySelector('[data-builder-layer-add]').disabled, false);
        assert.equal(first.querySelector('[data-builder-layer-copy]').disabled, true);
        applyBuilderLimits({ maxLayers: 32, maxObjects: 4000 });
        controller.updateLayerControls();
        assert.equal(root.querySelector('[data-builder-layer-add]').disabled, true);
        assert.equal(first.querySelector('[data-builder-layer-copy]').disabled, true);
    } finally { abort.abort(); applyBuilderLimits(); }
});
