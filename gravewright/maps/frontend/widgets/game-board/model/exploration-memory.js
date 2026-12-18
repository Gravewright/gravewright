const PREFIX = 'gravewright:exploration:v1:';
const MAX_MAPS = 8;

export function explorationKey(state, width, height, gm) {
    return PREFIX + JSON.stringify([state.viewerId, state.containerId, state.blockId,
        state.sceneId, width, height, gm ? 'preview' : 'player']);
}

export function packExploration(pixels) {
    const bits = new Uint8Array(Math.ceil(pixels.length / 32));
    for (let i = 0; i < pixels.length / 4; i++)
        if (pixels[i * 4 + 3] >= 128) bits[i >> 3] |= 1 << (i & 7);
    let result = '';
    for (const byte of bits) result += String.fromCharCode(byte);
    return btoa(result);
}

export function unpackExploration(encoded, pixels) {
    const bits = atob(encoded);
    if (bits.length !== Math.ceil(pixels.length / 32)) throw Error('Invalid exploration size');
    for (let i = 0; i < pixels.length / 4; i++) {
        const offset = i * 4;
        pixels[offset] = pixels[offset + 1] = pixels[offset + 2] = 255;
        pixels[offset + 3] = bits.charCodeAt(i >> 3) & (1 << (i & 7)) ? 255 : 0;
    }
}

export function paintVisionPolygons(ctx, polygons) {
    for (const polygon of polygons) {
        if (polygon.length < 6) continue;
        ctx.beginPath();
        ctx.moveTo(polygon[0], polygon[1]);
        for (let i = 2; i < polygon.length; i += 2) ctx.lineTo(polygon[i], polygon[i + 1]);
        ctx.closePath();
        ctx.fill();
    }
}

/** Personal, bounded geometry cache. Never stores map images or token contents. */
export class ExplorationMemory {
    #key;
    #canvas;
    #timer;
    #dirty = false;
    #warned = false;
    #pageHide = () => this.flush();
    scale;
    constructor(key, width, height) {
        this.#key = key;
        addEventListener("pagehide", this.#pageHide);
        this.scale = Math.min(1, 1024 / Math.max(width, height));
        this.#canvas = document.createElement('canvas');
        this.#canvas.width = Math.max(1, Math.ceil(width * this.scale));
        this.#canvas.height = Math.max(1, Math.ceil(height * this.scale));
        try {
            const record = JSON.parse(localStorage.getItem(key) || 'null');
            if (record?.width === this.#canvas.width && record?.height === this.#canvas.height) {
                const ctx = this.#canvas.getContext('2d');
                const image = ctx.createImageData(record.width, record.height);
                unpackExploration(record.bits, image.data);
                ctx.putImageData(image, 0, 0);
            }
        } catch (error) { this.#warn(error); }
    }
    get key() { return this.#key; }
    reveal(polygons) {
        if (!polygons.length) return;
        const ctx = this.#canvas.getContext('2d');
        ctx.setTransform(this.scale, 0, 0, this.scale, 0, 0);
        ctx.fillStyle = '#fff';
        paintVisionPolygons(ctx, polygons);
        this.#dirty = true;
        this.#timer ??= setTimeout(() => this.flush(), 1000);
    }
    mask(canvas, polygons) {
        if (canvas.width !== this.#canvas.width) canvas.width = this.#canvas.width;
        if (canvas.height !== this.#canvas.height) canvas.height = this.#canvas.height;
        const ctx = canvas.getContext('2d');
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.globalCompositeOperation = 'source-over';
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(this.#canvas, 0, 0);
        ctx.setTransform(this.scale, 0, 0, this.scale, 0, 0);
        ctx.globalCompositeOperation = 'destination-out';
        ctx.fillStyle = '#fff';
        paintVisionPolygons(ctx, polygons);
        ctx.globalCompositeOperation = 'source-over';
    }
    flush() {
        clearTimeout(this.#timer);
        this.#timer = undefined;
        if (!this.#dirty) return;
        this.#dirty = false;
        try {
            const {width, height} = this.#canvas;
            const entries = [];
            for (let i = 0; i < localStorage.length; i++) {
                const key = localStorage.key(i);
                if (key.startsWith(PREFIX) && key !== this.#key) {
                    let saved = 0;
                    try { saved = JSON.parse(localStorage.getItem(key))?.saved || 0; } catch { /* Evict corrupt entries first. */ }
                    entries.push({key, saved});
                }
            }
            entries.sort((a, b) => b.saved - a.saved);
            for (const entry of entries.slice(MAX_MAPS - 1)) localStorage.removeItem(entry.key);
            const pixels = this.#canvas.getContext('2d').getImageData(0, 0, width, height).data;
            localStorage.setItem(this.#key, JSON.stringify({width, height, saved: Date.now(), bits: packExploration(pixels)}));
        } catch (error) { this.#warn(error); }
    }
    dispose() {
        this.flush();
        removeEventListener("pagehide", this.#pageHide);
    }
    #warn(error) {
        if (!this.#warned) console.warn('Exploration cache unavailable; using in-memory exploration.', error);
        this.#warned = true;
    }
}
