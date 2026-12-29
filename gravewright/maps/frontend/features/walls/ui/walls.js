import { text as gwText } from '../../../shared/config/i18n/text.js';
import { wallPresets, wallPayload, hitWall, hitNode, snap, enclosed } from '../model/walls.js';
// Explicit lifecycle and repainting; these holders are plain local values.
const box = (value) => ({ value });
const derive = (read) => ({ get value() { return read(); } });
export function wallController(element, options) {
    const props = { ...options.props };
    const emit = options.emit;
    const reader = { state: () => options.read() };
    const writer = { command: (_a, _b, area, action, data) => options.command(area, action, data) };
    const root = box(), selected = box([]), clipboard = box([]), choice = box('normal'), picker = box(false), editing = box(), busy = box(false), error = box(''), clearConfirm = box(false);
    const context = box(), start = box(), cursor = box({ x: 0, y: 0 }), marquee = box();
    const preset = derive(() => wallPresets.find(p => p.id === choice.value));
    let drag, pendingNode, closed = false, cancelledByRightClick = false;
    let queue = Promise.resolve();
    const scope = { container: props.containerId, block: props.blockId };
    const abort = new AbortController();
    const rendered = derive(() => props.state.walls.map(w => {
        const edit = pendingNode || (drag?.type === 'node' ? drag : undefined);
        if (edit?.node) {
            const n = edit.node, to = edit.destination || cursor.value;
            return { ...w, ...(!edit.detach || w.id === n.wall.id ? Object.fromEntries([1, 2].filter(i => (!edit.detach || i === n.endpoint) && Math.hypot(w[`x${i}`] - n.x, w[`y${i}`] - n.y) <= 1).flatMap(i => [[`x${i}`, to.x], [`y${i}`, to.y]])) : {}) };
        }
        return w;
    }));
    async function run(area, action, data, after, { refreshOnError = false, onError, batches } = {}) {
        queue = queue.then(async () => {
            if (closed)
                return;
            busy.value = true;
            error.value = '';
            options.repaint();
            try {
                let result;
                for (const payload of batches || [data]) {
                    if (closed) return;
                    result = await writer.command(scope.container, scope.block, area, action, payload);
                }
                if (closed)
                    return;
                const state = await reader.state(scope.container, scope.block);
                if (!closed) {
                    emit('changed', state);
                    after?.(result);
                }
            }
            catch (cause) {
                if (!closed) {
                    onError?.(cause);
                    error.value = refreshOnError && cause?.message ? gwText(cause.message)
                        : gwText('Could not save the wall. Check the data and try again.');
                    if (refreshOnError) {
                        try {
                            const state = await reader.state(scope.container, scope.block);
                            if (!closed) emit('changed', state);
                        } catch { /* Keep the original command diagnostic; never replay an uncertain write. */ }
                    }
                }
            }
            finally {
                if (!closed) {
                    busy.value = false;
                    pendingNode = undefined;
                    options.repaint();
                }
            }
        });
        return queue;
    }
    function point(e) { const r = root.value.getBoundingClientRect(); return { x: (e.clientX - r.left - props.viewport.x) / props.viewport.scale, y: (e.clientY - r.top - props.viewport.y) / props.viewport.scale }; }
    function target(e) {
        const p = point(e);
        if (e.ctrlKey || e.metaKey)
            return p;
        return snap(p, props.state.walls, 10 / props.viewport.scale, e.shiftKey ? { type: props.gridType, cell: props.cell, ...props.origin } : undefined, drag?.type === 'node' ? drag.node : undefined);
    }
    function action(id) {
        const was = picker.value;
        cancel();
        editing.value = undefined;
        context.value = undefined;
        picker.value = id === 'wall' && !was;
        if (id === 'clear-walls')
            clearConfirm.value = true;
    }
    function choose(id) { choice.value = id; picker.value = false; emit('tool', 'wall'); }
    function stop(e) { e.preventDefault(); e.stopPropagation(); }
    function down(e) {
        cancelledByRightClick = false;
        if (e.button === 2 && (start.value || drag)) {
            stop(e);
            cancel();
            context.value = undefined;
            cancelledByRightClick = true;
            return;
        }
        if (e.button === 2 && hitWall(point(e), props.state.walls, 10 / props.viewport.scale)) {
            stop(e);
            return;
        }
        if (e.button !== 0 || props.tool === 'measure')
            return;
        stop(e);
        context.value = undefined;
        if (busy.value || picker.value || editing.value || clearConfirm.value)
            return;
        const p = point(e), node = hitNode(p, props.state.walls, 8 / props.viewport.scale), hit = hitWall(p, props.state.walls, 8 / props.viewport.scale);
        let type = 'draw';
        if (!start.value && node) {
            type = 'node';
            selected.value = [node.wall.id];
            cursor.value = { x: node.x, y: node.y };
        }
        else if (!start.value && hit) {
            type = 'select';
            if (!selected.value.includes(hit.id))
                selected.value = e.shiftKey ? [...selected.value, hit.id] : [hit.id];
            else if (e.shiftKey) {
                selected.value = selected.value.filter(id => id !== hit.id);
                return;
            }
        }
        else if (props.tool === 'select') {
            type = 'marquee';
            marquee.value = { from: p, to: p };
        }
        else if (start.value) {
            void create(target(e), !e.altKey);
            return;
        }
        else {
            start.value = target(e);
            cursor.value = start.value;
        }
        drag = { pointer: e.pointerId, type, from: p, to: p, node, detach: e.shiftKey, original: [...selected.value], additive: e.shiftKey };
        if (type === 'marquee' && !e.shiftKey)
            selected.value = [];
        root.value?.setPointerCapture(e.pointerId);
    }
    function move(e) {
        cursor.value = target(e);
        if (!drag) {
            return;
        }
        if (drag.pointer !== e.pointerId)
            return;
        stop(e);
        drag.to = point(e);
        if (drag.type === 'marquee') {
            marquee.value = { from: drag.from, to: drag.to };
            selected.value = [...new Set([...(drag.additive ? drag.original : []), ...props.state.walls.filter(w => enclosed(w, drag.from, drag.to)).map(w => w.id)])];
        }
    }
    function up(e) {
        if (!drag || drag.pointer !== e.pointerId)
            return;
        stop(e);
        const destination = target(e), d = drag;
        drag = undefined;
        root.value?.releasePointerCapture(e.pointerId);
        marquee.value = undefined;
        const released = point(e);
        const distance = Math.hypot(released.x - d.from.x, released.y - d.from.y) * props.viewport.scale;
        if (d.type === 'draw' && distance >= 5)
            void create(target(e), !e.altKey);
        if (d.type === 'node' && d.node) {
            if (distance < 3) {
                if (['wall', 'door'].includes(props.tool))
                    start.value = { x: d.node.x, y: d.node.y };
                return;
            }
            const p = destination;
            if (p.x === d.node.x && p.y === d.node.y) return;
            pendingNode = { ...d, destination: p };
            void run('walls', d.detach ? 'move-endpoint' : 'move-node', d.detach ? { wall_id: d.node.wall.id, endpoint: d.node.endpoint, to_x: p.x, to_y: p.y } : { from_x: d.node.x, from_y: d.node.y, to_x: p.x, to_y: p.y }, undefined, { refreshOnError: true });
        }
    }
    async function create(end, chain) {
        if (!start.value || Math.hypot(end.x - start.value.x, end.y - start.value.y) < 2)
            return;
        const from = start.value, kind = props.tool === 'door' ? 'door' : 'wall';
        start.value = kind === 'wall' && chain ? end : undefined;
        const p = preset.value;
        await run('walls', 'create', { kind, x1: from.x, y1: from.y, x2: end.x, y2: end.y, ...(kind === 'wall' ? { presentation: p.presentation, behavior: p.behavior, vertical: p.vertical } : {}) }, r => {
            selected.value = [r.wall.id];
            if (kind === 'wall' && p.vertical) {
                editing.value = r.wall;
                start.value = undefined;
            }
        });
        if (error.value)
            start.value = undefined;
    }
    function cancel() {
        if (drag && root.value?.hasPointerCapture(drag.pointer))
            root.value.releasePointerCapture(drag.pointer);
        drag = undefined;
        start.value = undefined;
        marquee.value = undefined;
    }
    function menu(e) {
        // Consume the context menu belonging to the cancellation gesture.
        // A subsequent idle right-click can still open the usual wall actions.
        if (cancelledByRightClick || start.value || drag) {
            stop(e);
            cancel();
            context.value = undefined;
            cancelledByRightClick = false;
            return;
        }
        const p = point(e), w = hitWall(p, props.state.walls, 10 / props.viewport.scale);
        if (!w)
            return;
        stop(e);
        start.value = undefined;
        if (!selected.value.includes(w.id))
            selected.value = [w.id];
        context.value = { x: e.clientX, y: e.clientY, world: p, wall: w };
    }
    function copy() { clipboard.value = props.state.walls.filter(w => selected.value.includes(w.id)).map(w => ({ ...w })); context.value = undefined; }
    function paste(p = cursor.value) {
        if (!clipboard.value.length)
            return;
        const minX = Math.min(...clipboard.value.flatMap(w => [w.x1, w.x2])), minY = Math.min(...clipboard.value.flatMap(w => [w.y1, w.y2]));
        void run('wall-selection', 'paste', { walls: clipboard.value.map(w => ({ ...wallPayload(w), door_state: w.door_state ?? 'closed', discovered: Boolean(w.discovered), x1: w.x1 + p.x - minX, y1: w.y1 + p.y - minY, x2: w.x2 + p.x - minX, y2: w.y2 + p.y - minY })) }, r => selected.value = r.walls);
        context.value = undefined;
    }
    function remove() {
        if (!selected.value.length || busy.value)
            return;
        const ids = [...selected.value], batches = [];
        // Each acknowledged batch respects the server/transport bounds and owns
        // its own retry receipt. Never turn a selection into a scene-wide clear.
        for (let offset = 0; offset < ids.length; offset += 500)
            batches.push({ wall_ids: ids.slice(offset, offset + 500) });
        cancel();
        context.value = undefined;
        options.confirm(ids.length, () => run('wall-selection', 'delete', batches[0], () => { selected.value = []; editing.value = undefined; },
            { batches, refreshOnError: true }));
    }
    function split(w, p) {
        if (w.kind === 'door')
            return;
        context.value = undefined;
        cancel();
        void run('walls', 'split', { wall_id: w.id, x: p.x, y: p.y });
    }
    function setDoorState(w, doorState) {
        context.value = undefined;
        void run('walls', 'update', { wall_id: w.id, version: w.version, door_state: doorState }, undefined, { refreshOnError: true });
    }
    function operate(w, lock = false) {
        if (lock) { setDoorState(w, w.door_state === 'locked' ? 'closed' : 'locked'); return; }
        if (props.gm && w.door_state === 'locked') { emit('door-locked', w.id); return; }
        context.value = undefined;
        void run('walls', 'door', { wall_id: w.id, door_state: w.door_state === 'open' ? 'closed' : 'open' }, result => {
            emit('door-operated', w.id);
            if (w.door_state === 'locked' && result?.wall?.door_state === 'locked') emit('door-locked', w.id);
        }, {
            refreshOnError: true,
            onError: cause => {
                if (w.door_state === 'locked' && cause?.message === 'This door cannot be operated.') emit('door-locked', w.id);
                else emit('door-error', cause?.message || 'Could not save the wall. Check the data and try again.');
            },
        });
    }
    function double(e) {
        const p = point(e), w = hitWall(p, props.state.walls, 8 / props.viewport.scale);
        if (!w)
            return;
        stop(e);
        cancel();
        if (w.kind === 'door') {
            operate(w);
            return;
        }
        if (!hitNode(p, [w], 8 / props.viewport.scale))
            split(w, p);
    }
    function edit(w) { editing.value = { ...w }; context.value = undefined; cancel(); }
    function key(e) {
        if (props.tool === 'managed')
            return;
        if (e.target instanceof Element && e.target.closest('input,textarea,select,[contenteditable=true],[role=dialog],.house-menu'))
            return;
        if (e.key === 'Escape') {
            cancel();
            selected.value = [];
            context.value = undefined;
            picker.value = false;
            clearConfirm.value = false;
            return;
        }
        if (busy.value)
            return;
        const mod = e.ctrlKey || e.metaKey;
        if (mod && e.key.toLowerCase() === 'a') {
            stop(e);
            selected.value = props.state.walls.map(w => w.id);
        }
        if (mod && e.key.toLowerCase() === 'c') {
            stop(e);
            copy();
        }
        if (mod && e.key.toLowerCase() === 'v') {
            stop(e);
            paste();
        }
        if (['Delete', 'Backspace'].includes(e.key) && selected.value.length) {
            stop(e);
            remove();
        }
    }
    root.value = element;
    const repaint = () => options.repaint();
    const events = { pointerdown: down, pointermove: move, pointerup: up, pointercancel: cancel, contextmenu: menu, dblclick: double };
    const listeners = Object.entries(events).map(([name, fn]) => { const handler = (e) => { fn(e); repaint(); }; element.addEventListener(name, handler); return [name, handler]; });
    const keyboard = (e) => { key(e); repaint(); };
    window.addEventListener('keydown', keyboard);
    return { get view() { return { selected: selected.value, clipboard: clipboard.value, choice: choice.value, picker: picker.value, editing: editing.value, busy: busy.value, error: error.value, clearConfirm: clearConfirm.value, context: context.value, start: start.value, cursor: cursor.value, preset: preset.value, rendered: rendered.value, marquee: marquee.value }; },
        call(name, ...args) { const methods = { action, choose, edit, copy, paste, remove, split, operate, setDoorState, double, cancel, run, closePicker: () => picker.value = false, closeEditor: () => editing.value = undefined, closeMenu: () => context.value = undefined, closeClear: () => clearConfirm.value = false }; const result = methods[name](...args); repaint(); return result; },
        update(next) { if (next.tool !== undefined && next.tool !== props.tool) {
            cancel();
            context.value = undefined;
            if (next.tool === 'managed') selected.value = [];
        } Object.assign(props, next);
            if (next.state) {
                const valid = new Set(next.state.walls.map(w => w.id));
                selected.value = selected.value.filter(id => valid.has(id));
            }
            repaint(); },
        destroy() { closed = true; abort.abort(); cancel(); for (const [name, fn] of listeners)
            element.removeEventListener(name, fn); window.removeEventListener('keydown', keyboard); } };
}
