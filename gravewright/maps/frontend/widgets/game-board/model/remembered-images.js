/** Nine places of an image's rectangle, slightly inside its edges, in scene coordinates. */
function places(row) {
    const angle = (row.rotation ?? 0) * Math.PI / 180, cos = Math.cos(angle), sin = Math.sin(angle);
    const x = row.natural_width * row.scale * .4, y = row.natural_height * row.scale * .4;
    return [-1, 0, 1].flatMap(i => [-1, 0, 1].map(j =>
        [row.x + i * x * cos - j * y * sin, row.y + i * x * sin + j * y * cos]));
}

function contains(polygon, [x, y]) {
    let inside = false;
    for (let i = 0, j = polygon.length - 2; i < polygon.length; j = i, i += 2) {
        const ax = polygon[i], ay = polygon[i + 1], bx = polygon[j], by = polygon[j + 1];
        if ((ay > y) !== (by > y) && x < (bx - ax) * (y - ay) / (by - ay) + ax) inside = !inside;
    }
    return inside;
}

/**
 * Whether the board looks from where the server judged its last answer. While a token
 * is dragged, or its move is still arriving, the images sent belong to another view.
 */
export function sameView(shown, served) {
    if (shown?.length !== served?.length) return false;
    const key = source => [source.x, source.y, source.radius || 0, source.elevation || 0].map(value => Math.round(value * 10)).join();
    const places = new Set(served.map(key));
    return shown.every(source => places.has(key(source)));
}

/**
 * Images that left sight, as they were last seen, for the explored terrain.
 *
 * The server stops sending an image in the dark, so its absence says nothing until
 * the place it occupied is seen again: only then it is known to be gone.
 */
export class RememberedImages {
    #scene;
    #images;
    #seen = new Map();
    #lost = new Map();
    #result = [];
    /** The scene's images followed by the remembered ones, marked `remembered`. */
    update(scene, images, active) {
        if (scene !== this.#scene || !active) {
            this.#scene = scene;
            this.#lost.clear();
            this.#seen = new Map();
            this.#images = undefined;
            if (!active) return images;
        }
        if (images === this.#images) return this.#result;
        const present = new Map(images.map(row => [row.id, row]));
        // Generated floors and walls are always sent: one that leaves was removed.
        for (const [id, row] of this.#seen)
            if (!present.has(id) && row.src && !row.surface && !row.surfacePlane) this.#lost.set(id, { ...row, remembered: true });
        for (const id of present.keys()) this.#lost.delete(id);
        this.#seen = present;
        this.#images = images;
        this.#merge();
        return this.#result;
    }
    /** Drop images whose place is in sight without them; true when any was dropped. */
    forget(polygons) {
        if (!this.#lost.size || !polygons.length) return false;
        let changed = false;
        for (const [id, row] of this.#lost)
            if (places(row).some(place => polygons.some(polygon => contains(polygon, place)))) {
                this.#lost.delete(id);
                changed = true;
            }
        if (changed) this.#merge();
        return changed;
    }
    get images() { return this.#result; }
    #merge() { this.#result = this.#lost.size ? [...this.#images, ...this.#lost.values()] : this.#images; }
}
