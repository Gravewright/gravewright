import { Sprite, Texture } from 'pixi.js';

/** Only pre-clipped, authenticated pixels enter this layer, above the viewed floor's fog. */
export class CrossLevelRaster {
    #board;
    #url;
    #abort;
    #layer;
    #texture;
    #bitmap;
    constructor(board) { this.#board = board; }
    sync(value) {
        if (value?.url === this.#url) return;
        this.clear();
        if (!value?.url) return;
        const url = new URL(value.url, location.href);
        if (url.origin !== location.origin || !url.pathname.endsWith('/cross-level-raster')) return;
        this.#url = value.url;
        const controller = this.#abort = new AbortController();
        void this.#load(url.href, value, controller);
    }
    async #load(url, value, controller) {
        let bitmap;
        let complete = false;
        try {
            const response = await fetch(url, { signal: controller.signal, credentials: 'same-origin', cache: 'no-store', redirect: 'error' });
            if (!response.ok) throw new Error(`Cross-level image request failed (${response.status}).`);
            if (response.headers.get('content-type')?.split(';')[0] !== 'image/png') throw new Error('Invalid cross-level image type.');
            const blob = await response.blob();
            if (blob.size > 2 * 1024 * 1024) throw new Error('Cross-level image exceeds its byte limit.');
            if (controller.signal.aborted) return;
            bitmap = await createImageBitmap(blob);
            if (controller.signal.aborted || this.#abort !== controller) return;
            if (bitmap.width > 512 || bitmap.height > 512) throw new Error('Cross-level image exceeds its pixel limit.');
            this.#bitmap = bitmap;
            this.#texture = Texture.from(bitmap);
            const sprite = new Sprite(this.#texture);
            sprite.width = value.width;
            sprite.height = value.height;
            this.#layer = this.#board.createLayer('native:cross-level-raster', 286);
            this.#layer.native().container.addChild(sprite);
            this.#board.crossLevelRaster?.(true);
            this.#board.invalidate();
            bitmap = undefined;
            complete = true;
        } catch (error) {
            if (error.name !== 'AbortError') console.warn('Cross-level view is unavailable.', error);
        } finally {
            bitmap?.close();
            if (!complete && this.#abort === controller) this.clear();
        }
    }
    clear() {
        this.#abort?.abort();
        this.#abort = undefined;
        this.#url = undefined;
        this.#layer?.dispose(); this.#layer = undefined;
        this.#texture?.destroy(true); this.#texture = undefined;
        this.#bitmap?.close(); this.#bitmap = undefined;
        this.#board.crossLevelRaster?.(false);
        this.#board.invalidate?.();
    }
}
