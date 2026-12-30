import { BlurFilter, ColorMatrixFilter, CanvasSource, Container, Graphics, Rectangle, Sprite, Text, Texture } from "pixi.js";
import { createPixiApplication } from "./pixi-application.js";
import { AssetReferencePool } from "../model/asset-reference-pool.js";
import { drawGuarded } from "../model/render-guard.js";
/**
 * What modules draw on the map. The module SDK speaks to it in plain data (positions, sizes,
 * colors) and never receives an engine object, so the engine can change without breaking modules.
 *
 * Tokens are SVG over the board's canvas. Layers above them therefore need a canvas of their own,
 * created when the first one appears and removed with the last. What the board hides from this
 * member (vision, manual fog and unexplored cells) is erased from it, as it covers the canvas below.
 */
const ORDER = { aboveMap: 130, belowTokens: 190 };
const VEILS = ["native:vision", "native:fog", "native:cells"];
/** An SVG has no pixels of its own; this many keep it sharp at the sizes a map uses. */
const SVG_SIDE = 512;
const IMAGE_SIDE = 4096;
async function loadImage(url) {
    const image = new Image();
    image.src = url;
    await image.decode();
    const width = image.naturalWidth || SVG_SIDE, height = image.naturalHeight || SVG_SIDE;
    const vector = /\.svg$/i.test(new URL(url, location.href).pathname);
    const scale = vector ? SVG_SIDE / Math.max(width, height) : Math.min(1, IMAGE_SIDE / Math.max(width, height));
    // Drawn once here: the texture keeps pixels only, whatever the file was.
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    // Mipmaps keep a large image clean when it is drawn small.
    const texture = new Texture({ source: new CanvasSource({ resource: canvas, autoGenerateMipmaps: true }) });
    loaded.set(url, texture);
    return texture;
}
const loaded = new Map();
const images = new AssetReferencePool(loadImage, async (url) => {
    loaded.get(url)?.destroy(true);
    loaded.delete(url);
});
/** Pixi hands text canvases back to its pool after upload, so a lost context needs them again. */
export function forgetText(root) {
    const pending = [root];
    while (pending.length) {
        const node = pending.pop();
        if (node instanceof Text)
            node.unload();
        if (node.children)
            pending.push(...node.children);
    }
}
/** One thing a module drew. `paint` takes its looks and `place` where it stands. */
class ModuleObject {
    #owner;
    #kind;
    #image;
    #media;
    #mediaTexture;
    #mask;
    #filters = [];
    #revision = 0;
    #removed = false;
    #at = { x: 0, y: 0, scale: 1, rotation: 0, opacity: 1, visible: true, screen: false, offsetX: 0, offsetY: 0 };
    constructor(owner, layer, kind) {
        this.#owner = owner;
        this.#kind = kind;
        this.node = kind === "sprite" ? new Sprite(Texture.EMPTY) : kind === "text" ? new Text({ text: "" }) : new Graphics();
        this.container = new Container();
        this.container.addChild(this.node);
        this.layer = layer;
        layer.container.addChild(this.container);
    }
    /** Filter the content first, then clip it. Host fog/vision stays outside this subtree. */
    effects(mask, definitions) {
        const next = [];
        try {
            for (const definition of definitions) {
                const filter = definition.type === 'blur'
                    ? new BlurFilter({ strength: definition.value, quality: 2, resolution: 1 }) : new ColorMatrixFilter();
                next.push(filter);
                if (definition.type === 'blur') continue;
                if (definition.type === 'tint') filter.tint(definition.color, false);
                else if (definition.type === 'saturation') filter.saturate(definition.value - 1, false);
                else if (definition.type === 'contrast') filter.contrast(definition.value - 1, false);
                else filter[definition.type](definition.value, false);
            }
        } catch (error) { for (const filter of next) filter.destroy(); throw error; }
        this.node.filters = next;
        for (const filter of this.#filters) filter.destroy();
        this.#filters = next;
        this.container.mask = null;
        this.#mask?.destroy(); this.#mask = undefined;
        if (mask) {
            const graphic = new Graphics();
            if (mask.shape === 'rect') graphic.rect(mask.x, mask.y, mask.width, mask.height);
            else if (mask.shape === 'circle') graphic.circle(mask.x, mask.y, mask.radius);
            else graphic.poly(mask.points, true);
            graphic.fill(0xffffff);
            this.container.addChild(graphic);
            this.#mask = graphic; this.container.mask = graphic;
        }
        this.#filterBounds();
        this.#owner.changed(this.layer);
    }
    #filterBounds() {
        if (!this.#filters.length) { this.node.filterArea = null; return; }
        // Bound intermediate textures to the current viewport, including off-screen art.
        const { width, height } = this.#owner.viewport;
        this.node.filterArea = new Rectangle(0, 0, width, height);
        const resolution = Math.min(1, Math.sqrt(4194304 / Math.max(1, width * height)));
        for (const filter of this.#filters) filter.resolution = resolution;
    }
    paint(look) {
        if (this.#kind === "sprite")
            this.#paintSprite(look);
        else if (this.#kind === "text")
            this.#paintText(look);
        else
            this.#paintShape(look);
        this.#owner.changed(this.layer);
    }
    #paintShape({ shape, radius, width, height, anchor, points, fill, stroke, strokeWidth }) {
        const graphics = this.node.clear();
        if (shape === "circle")
            graphics.circle(0, 0, radius);
        else if (shape === "ellipse")
            graphics.ellipse(0, 0, width / 2, height / 2);
        else if (shape === "rect")
            graphics.rect(-width * anchor.x, -height * anchor.y, width, height);
        else
            graphics.poly(points, shape === "polygon");
        if (fill)
            graphics.fill({ color: fill.color, alpha: fill.alpha });
        if (stroke && strokeWidth)
            graphics.stroke({ width: strokeWidth, color: stroke.color, alpha: stroke.alpha, join: "round", cap: "round" });
    }
    #paintText({ text, font, size, bold, color, align, maxWidth, anchor, stroke, strokeWidth }) {
        const node = this.node;
        node.text = text;
        node.style = {
            fontFamily: font, fontSize: size, fontWeight: bold ? "bold" : "normal", fill: { color: color.color, alpha: color.alpha }, align,
            ...(maxWidth ? { wordWrap: true, wordWrapWidth: maxWidth, breakWords: true } : {}),
            ...(stroke && strokeWidth ? { stroke: { color: stroke.color, alpha: stroke.alpha, width: strokeWidth, join: "round" } } : {}),
        };
        node.anchor.set(anchor.x, anchor.y);
        node.resolution = this.#resolution();
    }
    #paintSprite({ asset, resource, width, height, anchor }) {
        this.node.anchor.set(anchor.x, anchor.y);
        const size = () => {
            const { texture } = this.node, ratio = texture.width / texture.height || 1;
            this.#size = { width: width ?? (height ? height * ratio : texture.width), height: height ?? (width ? width / ratio : texture.height) };
            this.#transform();
        };
        if (resource) {
            if (this.#media !== resource) {
                this.#mediaTexture?.destroy(true);
                this.#media = resource;
                this.#mediaTexture = new Texture({ source: new CanvasSource({ resource, autoGenerateMipmaps: false }) });
                this.node.texture = this.#mediaTexture;
            }
            this.#mediaTexture.source.resize(resource.width, resource.height);
            this.#mediaTexture.source.update();
            size();
            return;
        }
        if (asset === this.#image) {
            size();
            return;
        }
        const revision = ++this.#revision, before = this.#image;
        this.#image = asset;
        void images.acquire(asset).then((texture) => {
            // Replaced or removed while it loaded: that change already released it.
            if (this.#removed || revision !== this.#revision)
                return;
            this.node.texture = texture ?? Texture.EMPTY;
            if (before)
                images.release(before);
            size();
            this.#owner.changed(this.layer);
            if (!texture)
                this.layer.missing?.(asset);
        });
    }
    #size;
    /** Where it stands, in map pixels; with `screen` it keeps its size on the screen at any zoom. */
    place(at) {
        Object.assign(this.#at, at);
        this.#transform();
        this.#owner.changed(this.layer);
    }
    zoomed() {
        this.#filterBounds();
        if (this.#at.screen)
            this.#transform();
        if (this.#kind === "text" && this.node.resolution !== this.#resolution())
            this.node.resolution = this.#resolution();
    }
    #resolution() { return this.#at.screen ? this.#owner.density : this.#owner.textResolution; }
    #transform() {
        const { x, y, scale, scaleX = 1, scaleY = 1, rotation, opacity, visible, screen, offsetX, offsetY } = this.#at, node = this.container;
        const unit = screen ? 1 / this.#owner.zoom : 1;
        node.position.set(x + offsetX * unit, y + offsetY * unit);
        const size = this.#size;
        if (size)
            node.scale.set(scale * scaleX * unit * size.width / (this.node.texture.width || 1), scale * scaleY * unit * size.height / (this.node.texture.height || 1));
        else
            node.scale.set(scale * scaleX * unit, scale * scaleY * unit);
        node.angle = rotation;
        node.alpha = opacity;
        node.visible = visible;
    }
    remove() {
        if (this.#removed)
            return;
        this.#removed = true;
        this.#revision++;
        this.layer.objects.delete(this);
        this.container.removeFromParent();
        this.container.mask = null;
        this.container.destroy({ children: true });
        for (const filter of this.#filters) filter.destroy();
        this.#filters = [];
        this.#mediaTexture?.destroy(true);
        if (this.#image)
            images.release(this.#image);
        this.#owner.changed(this.layer);
    }
}
/** The canvas over the tokens. */
class Overlay {
    world = new Container({ isRenderGroup: true });
    projected = new Container({ isRenderGroup: true });
    #veils = new Container();
    #copies = new Map();
    #application;
    #closed = false;
    constructor(host, changed) {
        this.element = document.createElement("div");
        this.element.className = "game-board__overlay";
        this.element.setAttribute("aria-hidden", "true");
        // First among its siblings: doors and the tools of the table stay over it.
        host.prepend(this.element);
        this.world.sortableChildren = true;
        this.projected.sortableChildren = true;
        void createPixiApplication({ resizeTo: this.element, backgroundAlpha: 0, antialias: true, autoDensity: true, autoStart: false,
            resolution: Math.min(devicePixelRatio, 2) }).then((application) => {
            if (this.#closed) {
                this.#release(application);
                return;
            }
            this.#application = application;
            application.stage.addChild(this.world, this.#veils, this.projected);
            this.element.append(application.canvas);
            application.canvas.addEventListener("webglcontextrestored", () => {
                forgetText(application.stage);
                this.recover();
                changed();
            });
            changed();
        }).catch((error) => console.error("[gravewright] the layer over the tokens failed to start", error));
    }
    get ready() { return !!this.#application; }
    resize() { this.#application?.resize(); }
    recover() { this.#application?.renderer.resetState(); }
    /** The covers of the board, cut out of this canvas. They share its textures. */
    sync(view, covers) {
        this.world.position.set(view.x, view.y);
        this.world.scale.set(view.scale);
        this.projected.position.copyFrom(this.world.position);
        this.projected.scale.copyFrom(this.world.scale);
        this.#veils.position.copyFrom(this.world.position);
        this.#veils.scale.copyFrom(this.world.scale);
        const kept = new Set();
        for (const container of covers)
            if (container?.visible)
                for (const original of container.children) {
                    if (!(original instanceof Sprite) || !original.visible)
                        continue;
                    kept.add(original);
                    let copy = this.#copies.get(original);
                    if (!copy) {
                        copy = new Sprite(original.texture);
                        copy.blendMode = "erase";
                        this.#copies.set(original, copy);
                        this.#veils.addChild(copy);
                    }
                    copy.texture = original.texture;
                    copy.position.copyFrom(original.position);
                    copy.scale.copyFrom(original.scale);
                    copy.alpha = original.alpha * container.alpha;
                }
        for (const [original, copy] of this.#copies)
            if (!kept.has(original)) {
                this.#copies.delete(original);
                copy.destroy();
            }
    }
    render() { this.#application?.render(); }
    #release(application) {
        // Other boards and previews share Pixi's global pools.
        try {
            application.destroy({ removeView: true, releaseGlobalResources: false }, { children: true });
        }
        catch { /* Already torn down. */ }
    }
    close() {
        if (this.#closed)
            return;
        this.#closed = true;
        if (this.#application)
            this.#release(this.#application);
        else {
            this.world.destroy({ children: true });
            this.projected.destroy({ children: true });
            this.#veils.destroy({ children: true });
        }
        this.element.remove();
    }
}
export class ModuleGraphics {
    #board;
    #layers = new Set();
    #groups = new Map();
    #overlay;
    #overlayDirty = false;
    /** `board` lends { host, world, view, density, textResolution, cover(id), invalidate(over) }. */
    constructor(board) { this.#board = board; }
    get zoom() { return this.#board.view().scale || 1; }
    get viewport() { return { width: this.#board.host.clientWidth, height: this.#board.host.clientHeight }; }
    get density() { return this.#board.density(); }
    get textResolution() { return this.#board.textResolution(); }
    /** The layers on one canvas, for the guard around its frame. */
    layers(over) { return [...this.#layers].filter((layer) => (layer.position === "aboveTokens") === over); }
    changed(layer) {
        const over = layer.position === "aboveTokens";
        if (over)
            this.#overlayDirty = true;
        this.#board.invalidate(over);
    }
    #group(position) {
        if (position === "aboveTokens") {
            this.#overlay ??= new Overlay(this.#board.host, () => { this.#overlayDirty = true; this.#board.invalidate(true); });
            return this.#overlay.world;
        }
        let group = this.#groups.get(position);
        if (!group) {
            // A render group: moving the map moves all of it at once instead of each object.
            group = new Container({ isRenderGroup: true });
            group.zIndex = ORDER[position];
            group.sortableChildren = true;
            this.#board.world.addChild(group);
            this.#groups.set(position, group);
        }
        return group;
    }
    /** `failed(error)` hears that the layer could not be drawn and is off; `missing(url)`, that an image did not load. */
    addLayer({ position, order = 0, failed, missing }) {
        let group = this.#group(position), coverage;
        const container = new Container(), layer = { position, container, objects: new Set(), failed, missing,
            attach: () => { group.addChild(container); }, detach: () => { container.removeFromParent(); } };
        container.zIndex = order;
        layer.attach();
        this.#layers.add(layer);
        const remove = () => {
            if (!this.#layers.delete(layer))
                return;
            for (const object of [...layer.objects])
                object.remove();
            container.removeFromParent();
            container.destroy({ children: true });
            this.changed(layer);
            if (position === "aboveTokens" && !this.layers(true).length) {
                this.#overlay.close();
                this.#overlay = undefined;
            }
        };
        return {
            // Only authoritative presentation coverage reaches this host method.
            // The outer mask clips authored filters, masks and animated positions.
            project: rectangles => {
                if (position !== 'aboveTokens') throw new Error('A projected presentation needs an overlay layer.');
                group = this.#overlay.projected;
                if (container.parent !== group) group.addChild(container);
                container.mask = null;
                coverage?.destroy();
                coverage = new Graphics();
                for (const rect of rectangles) coverage.rect(rect.x, rect.y, rect.width, rect.height);
                coverage.fill('white');
                container.addChild(coverage);
                container.mask = coverage;
                this.changed(layer);
            },
            add: (kind) => {
                const object = new ModuleObject(this, layer, kind);
                layer.objects.add(object);
                return object;
            },
            set: ({ visible, opacity, order: next }) => {
                if (visible !== undefined)
                    container.visible = visible;
                if (opacity !== undefined)
                    container.alpha = opacity;
                if (next !== undefined)
                    container.zIndex = next;
                this.changed(layer);
            },
            remove,
        };
    }
    zoomed() {
        for (const layer of this.#layers)
            for (const object of layer.objects)
                object.zoomed();
    }
    resize() {
        this.#overlay?.resize();
        for (const layer of this.#layers.values()) for (const object of layer.objects) object.zoomed();
    }
    /** Draws the board's frame, whose canvas also holds the layers under the tokens. */
    drawBoard(draw, recover) {
        drawGuarded(draw, this.layers(false), recover, (layer, error) => layer.failed?.(error));
    }
    /** Draws the canvas over the tokens, when it or the board under it changed. */
    drawOverlay(boardChanged) {
        const overlay = this.#overlay;
        if (!overlay?.ready || !boardChanged && !this.#overlayDirty)
            return;
        this.#overlayDirty = false;
        overlay.sync(this.#board.view(), VEILS.map((id) => this.#board.cover(id)));
        drawGuarded(() => overlay.render(), this.layers(true), () => overlay.recover(), (layer, error) => layer.failed?.(error));
    }
    destroy() {
        for (const layer of [...this.#layers]) {
            for (const object of [...layer.objects])
                object.remove();
            this.#layers.delete(layer);
        }
        this.#overlay?.close();
        this.#overlay = undefined;
        for (const group of this.#groups.values())
            group.destroy({ children: true });
        this.#groups.clear();
    }
}
