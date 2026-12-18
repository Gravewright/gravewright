const arrows = new Set(['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight']);

/** Coalesce chorded arrows into one step; retain at most one repeat during a save. */
export class TokenArrows {
    held = new Set();
    frame = 0;
    pending;
    waiting = false;
    repeat = false;

    constructor(move, request = callback => requestAnimationFrame(callback), cancel = id => cancelAnimationFrame(id)) {
        this.move = move;
        this.request = request;
        this.cancel = cancel;
    }

    direction() {
        return {
            x: Number(this.held.has('ArrowRight')) - Number(this.held.has('ArrowLeft')),
            y: Number(this.held.has('ArrowDown')) - Number(this.held.has('ArrowUp')),
        };
    }

    press(key) {
        if (!arrows.has(key)) return false;
        this.held.add(key);
        this.schedule();
        return true;
    }

    schedule(repeat = false) {
        this.pending = this.direction();
        this.repeat = repeat;
        if (this.frame) return;
        this.frame = this.request(() => {
            this.frame = 0;
            const direction = this.pending;
            this.pending = undefined;
            this.repeat = false;
            this.waiting = !!(direction.x || direction.y) && this.move(direction) === false && this.held.size > 0;
        });
    }

    release(key) {
        this.held.delete(key);
        if (this.repeat) this.pending = this.direction();
        // A quick tap still gets its first step. A repeat waiting for the server
        // uses the keys still held when the preceding operation finishes.
        if (!this.held.size) this.waiting = false;
    }

    resume() {
        if (!this.waiting) return;
        this.waiting = false;
        this.schedule(true);
    }

    clear() {
        this.cancel(this.frame);
        this.frame = 0;
        this.pending = undefined;
        this.waiting = false;
        this.repeat = false;
        this.held.clear();
    }
}
