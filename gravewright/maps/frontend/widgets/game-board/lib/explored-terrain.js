import {ColorMatrixFilter, Container, Graphics, Sprite} from 'pixi.js';

/** Terrain-only copy: the opaque backing keeps live tokens and effects under fog. */
export class ExploredTerrain {
    container = new Container();
    #backing = new Graphics();
    #tiles = new Container();
    #images = new Container();
    #mask = new Sprite();
    #copies = new Map();
    #filter = new ColorMatrixFilter();
    #size = '';
    constructor() {
        this.#tiles.sortableChildren = true;
        this.#images.sortableChildren = true;
        this.#filter.desaturate();
        this.#filter.brightness(.45, true);
        const terrain = new Container();
        terrain.addChild(this.#backing, this.#tiles, this.#images);
        terrain.filters = [this.#filter];
        this.container.addChild(terrain, this.#mask);
        terrain.mask = this.#mask;
        this.container.zIndex = 286;
    }
    update(texture, scale, width, height) {
        this.#mask.texture = texture;
        this.#mask.scale.set(1 / scale);
        const size = `${width}:${height}`;
        if (this.#size !== size) {
            this.#size = size;
            this.#backing.clear().rect(0, 0, width, height).fill('#111111');
        }
    }
    sync(tiles, images, remembered) {
        const retained = new Set();
        for (const [source, target] of [[tiles, this.#tiles], [images, this.#images], [remembered, this.#images]]) {
            for (const original of source?.children || []) {
                // Text, controls, GM-only art and all other layers are deliberately excluded.
                if (!(original instanceof Sprite) || original.destroyed || !original.texture?.source) continue;
                retained.add(original);
                let copy = this.#copies.get(original);
                if (!copy) {
                    copy = new Sprite(original.texture);
                    this.#copies.set(original, copy);
                    target.addChild(copy);
                }
                copy.texture = original.texture;
                copy.position.copyFrom(original.position);
                copy.scale.copyFrom(original.scale);
                copy.pivot.copyFrom(original.pivot);
                copy.skew.copyFrom(original.skew);
                copy.anchor.copyFrom(original.anchor);
                copy.rotation = original.rotation;
                copy.alpha = original.alpha;
                copy.tint = original.tint;
                copy.visible = original.visible;
                copy.zIndex = original.zIndex;
            }
        }
        for (const [original, copy] of this.#copies) {
            if (retained.has(original)) continue;
            copy.destroy(); // Shared source textures belong to the terrain loader.
            this.#copies.delete(original);
        }
    }
    destroy() {
        this.container.destroy({children: true});
        this.#filter.destroy();
        this.#copies.clear();
    }
}
