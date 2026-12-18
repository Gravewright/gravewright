/** Follow one stable controlled selection, only after it actually moves. */
export class TokenCamera {
    #id;
    #point;
    update(view, grid, gm = false) {
        const candidates = view.interactive && !view.marquee && (!view.route.length || view.walking)
            ? view.displayed.filter(token => view.selected.includes(token.id)
                && token.canControl && (gm || !token.hidden)) : [];
        const token = candidates.find(token => token.id === this.#id) || candidates[0];
        if (!token) { this.#id = this.#point = undefined; return; }
        const point = {
            x: grid.x + (token.gridX + token.cells / 2) * grid.cell,
            y: grid.y + (token.gridY + (token.heightCells ?? token.cells) / 2) * grid.cell,
            halfWidth: token.cells * grid.cell / 2,
            halfHeight: (token.heightCells ?? token.cells) * grid.cell / 2,
        };
        if (token.id !== this.#id) {
            this.#id = token.id;
            this.#point = point;
            return;
        }
        // A held token stays attached to the pointer. Reframe once it is released.
        if (view.dragging) return;
        const moved = Math.hypot(point.x - this.#point.x, point.y - this.#point.y) > .001;
        this.#point = point;
        if (moved) return point;
    }
}
