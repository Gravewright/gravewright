/** Paint private training labels directly over the existing tabletop raster. */
import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { HttpClient } from '/static/gravewright_modules/http-client.js';
import { registerEscapeClose } from '/static/gravewright_web/escape.js';
import { getPath, mergePatch } from '/static/gravewright_web/vendor/datastar-1.0.3.js';

const root = document.querySelector('#table-workspace');
const template = document.querySelector('#wall-training-toolbar');
if (root?.dataset.role === 'gm' && template) {
    const translator = createTranslator(), t = (key, params) => translator.t(key, params);
    let current;
    function open() {
        const sceneId = window.gravewrightMaps?.current?.id;
        const surface = document.querySelector('.game-board__surface');
        if (!sceneId || !surface) return;
        const panel = template.content.firstElementChild.cloneNode(true), abort = new AbortController();
        const { signal } = abort, http = new HttpClient(undefined, () => signal);
        const url = `/api/maps/${encodeURIComponent(sceneId)}/wall-training`;
        const $ = selector => panel.querySelector(selector);
        const canvas = document.createElement('canvas'), ctx = canvas.getContext('2d');
        canvas.className = 'wall-training-overlay'; canvas.tabIndex = 0;
        canvas.dataset.toolShortcuts = 'w e g i a d - + =';
        const brush = document.createElement('div');
        brush.className = 'wall-training-cursor'; brush.hidden = true;
        brush.setAttribute('aria-hidden', 'true');
        const mask = document.createElement('canvas'), maskContext = mask.getContext('2d');
        const draft = document.createElement('canvas'), draftContext = draft.getContext('2d');
        let state, label = 'wall', busy = false, preview = null, shape = 'brush', cursor, pending, stroke, frame = 0;
        const sizes = { paint: Number($('[data-training-size]').value), remove: Number($('[data-training-size]').value) };
        const activeShape = () => label === 'remove' ? 'brush' : shape;
        const sizeKey = () => label === 'remove' ? 'remove' : 'paint';
        const undo = [], redo = [];
        let historyAction = null, errorMessage = '';
        let rasterDirty = true;
        const button = document.querySelector('[data-dock-tool=wall-training]');
        const previousTool = getPath('_tool');
        mergePatch({ _tool: 'wall-training' });
        const close = () => {
            if (signal.aborted) return;
            abort.abort(); cancelAnimationFrame(frame); resize.disconnect(); layerObserver.disconnect(); unescape(); stopTranslation();
            panel.remove(); canvas.remove(); brush.remove(); current = null;
            state = preview = pending = stroke = cursor = null;
            undo.length = redo.length = 0;
            for (const layer of [canvas, mask, draft]) layer.width = layer.height = 0;
            if (getPath('_tool') === 'wall-training') mergePatch({ _tool: previousTool });
            button?.setAttribute('aria-pressed', 'false'); button?.focus({ preventScroll: true });
            button?.classList.remove('game-dock__item--on');
        };
        surface.append(canvas, brush); root.append(panel);
        const unescape = registerEscapeClose(panel, () => { if (stroke) cancel(); else close(); });
        current = { sceneId, close };
        $('[data-training-close]').addEventListener('click', close, { signal });
        function error(message = '') {
            errorMessage = message;
            $('[data-training-error]').textContent = t(errorMessage);
            $('[data-training-error]').hidden = !errorMessage;
        }
        function translate() {
            for (const el of panel.querySelectorAll('[data-copy]')) el.textContent = t(el.dataset.copy);
            panel.setAttribute('aria-label', t('Detect walls'));
            for (const el of panel.querySelectorAll('[data-tip]')) el.title = t(el.dataset.tip);
            for (const el of panel.querySelectorAll('[data-aria]')) el.setAttribute('aria-label', t(el.dataset.aria));
            canvas.setAttribute('aria-label', t('Paint wall samples on the map'));
            panel.querySelector('[role=group]').setAttribute('aria-label', t('Sample class'));
            error(errorMessage);
            render();
        }
        function render() {
            panel.setAttribute('aria-busy', String(busy && pending?.action !== 'paint'));
            const progressMessage = busy && pending?.action === 'detect' ? 'Training and detecting…'
                : busy && pending?.action === 'refine' ? 'Refining…' : '';
            const progress = $('[data-training-progress]');
            progress.hidden = !progressMessage;
            $('[data-training-progress-label]').textContent = progressMessage ? t(progressMessage) : '';
            progress.querySelector('progress').setAttribute('aria-label', progressMessage ? t(progressMessage) : '');
            for (const el of panel.querySelectorAll('[data-training-label],select,input')) el.disabled = !state || !!preview;
            $('[data-training-shape]').disabled = !state || !!preview || label === 'remove';
            $('[data-training-shape]').value = activeShape();
            $('[data-training-size]').value = sizes[sizeKey()];
            $('[data-training-architecture]').disabled = !state || busy || !!pending || !!preview;
            $('[data-training-paint-controls]').hidden = !!preview;
            $('[data-training-detect]').hidden = !!preview;
            $('[data-training-review]').hidden = !preview;
            $('[data-training-detect]').disabled = busy || !!stroke || (!!state && !pending && state.wallRegions < state.minimumWallRegions);
            $('[data-training-sample-count]').hidden = !state || !!preview;
            $('[data-training-guide]').hidden = !!preview;
            $('[data-training-sample-count]').textContent = state ? t('Wall samples: {0}/{1} (minimum)', [state.wallRegions, state.minimumWallRegions]) : '';
            $('[data-training-confirm]').disabled = busy || !preview?.segments.length || (!!pending && pending.action !== 'confirm');
            $('[data-training-refine]').disabled = busy || !preview?.segments.length || !!preview?.refined || (!!pending && pending.action !== 'refine');
            $('[data-training-more]').disabled = busy || !!pending;
            $('[data-training-undo]').disabled = !state || busy || !!pending || !!stroke || !!preview || !undo.length;
            $('[data-training-redo]').disabled = !state || busy || !!pending || !!stroke || !!preview || !redo.length;
            $('[data-training-detect]').textContent = t(pending && !busy ? 'Retry' : !state ? 'Reload' : 'Detect walls');
            $('[data-training-confirm]').textContent = t(pending?.action === 'confirm' && !busy ? 'Retry' : 'Confirm');
            $('[data-training-refine]').textContent = t(pending?.action === 'refine' && !busy ? 'Retry' : 'Refine');
            canvas.toggleAttribute('data-review', !!preview);
            $('[data-training-thickness]').hidden = $('[data-training-size-keys]').hidden = !['brush', 'line'].includes(activeShape());
            $('[data-training-polygon-hint]').hidden = activeShape() !== 'polygon';
            $('[data-training-size-value]').textContent = t('{0} px', [translator.number(Number($('[data-training-size]').value))]);
            queue();
        }
        function accept(next) {
            if (window.gravewrightMaps?.current?.id !== sceneId || !surface.isConnected) { close(); return; }
            state = next; mask.width = draft.width = state.width; mask.height = draft.height = state.height;
            for (const sample of state.samples) {
                const [x, y, size] = sample.bounds;
                maskContext.fillStyle = sample.label === null ? '#ad8aff' : sample.label ? '#50e1a0' : '#ff7785';
                if (sample.mask == null) maskContext.fillRect(x, y, size, size);
                else for (const [dx, dy, length] of sample.mask) maskContext.fillRect(x + dx, y + dy, length, 1);
            }
            preview = next.preview || null; cursor ??= [Math.floor(state.width / 2), Math.floor(state.height / 2)];
        }
        function view() {
            const viewport = window.gravewrightMaps?.board?.viewport();
            return viewport && state ? { ...viewport, scale: viewport.scale * state.pixelScale } : null;
        }
        function queueCursor() { if (!frame && !signal.aborted) frame = requestAnimationFrame(paint); }
        function queue() { rasterDirty = true; queueCursor(); }
        function paint() {
            frame = 0;
            const v = view();
            brush.hidden = !v || !cursor || !!preview || activeShape() !== 'brush';
            if (!brush.hidden) {
                const diameter = Number($('[data-training-size]').value) * v.scale;
                Object.assign(brush.style, {
                    width: `${diameter}px`, height: `${diameter}px`,
                    transform: `translate(${v.x + cursor[0] * v.scale - diameter / 2}px, ${v.y + cursor[1] * v.scale - diameter / 2}px)`,
                    borderColor: label === 'remove' ? '#fff' : label === 'ignore' ? '#ad8aff' : label === 'wall' ? '#50e1a0' : '#ff7785',
                });
            }
            // Pointer hover only moves the ring; the sample raster stays cached.
            if (!rasterDirty) return;
            rasterDirty = false;
            const box = surface.getBoundingClientRect(), ratio = window.devicePixelRatio || 1;
            const width = Math.round(box.width * ratio), height = Math.round(box.height * ratio);
            if (canvas.width !== width || canvas.height !== height) { canvas.width = width; canvas.height = height; }
            ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.clearRect(0, 0, width, height);
            if (!v) return;
            ctx.setTransform(ratio * v.scale, 0, 0, ratio * v.scale, ratio * v.x, ratio * v.y);
            ctx.save(); ctx.beginPath(); ctx.rect(0, 0, state.width, state.height); ctx.clip();
            if (preview) {
                ctx.strokeStyle = '#ffd166'; ctx.lineWidth = 2 / v.scale;
                ctx.beginPath();
                for (const [x1, y1, x2, y2] of preview.segments) {
                    ctx.moveTo(x1 / state.pixelScale, y1 / state.pixelScale);
                    ctx.lineTo(x2 / state.pixelScale, y2 / state.pixelScale);
                }
                ctx.stroke();
            } else {
                ctx.globalAlpha = .48; ctx.imageSmoothingEnabled = false;
                ctx.drawImage(stroke ? draft : mask, 0, 0);
            }
            ctx.restore();
        }
        async function load() {
            if (busy) return;
            busy = true; error(); render();
            try { const next = await http.get(url); if (!signal.aborted) { accept(next); pending = null; } }
            catch (cause) { if (!signal.aborted) error(cause.message || 'Could not load wall training.'); }
            finally { if (!signal.aborted) { busy = false; render(); } }
        }
        async function send(payload) {
            if (busy || signal.aborted) return;
            if (window.gravewrightMaps?.current?.id !== sceneId || !surface.isConnected) { close(); return; }
            pending = payload; busy = true; error(); render();
            try {
                const next = await http.post(url, payload, { timeoutMs: 60000 });
                if (!signal.aborted) {
                    if (payload.action === 'paint' && next.edit) {
                        undo.push(next.edit); if (undo.length > 50) undo.shift(); redo.length = 0;
                    } else if (payload.action === 'restore' && next.edit && historyAction) {
                        const from = historyAction === 'undo' ? undo : redo, to = historyAction === 'undo' ? redo : undo;
                        from.pop(); to.push(next.edit);
                    }
                    historyAction = null;
                    accept(next); pending = null;
                    if (Object.hasOwn(next, 'confirmed')) { close(); return; }
                    if (next.preview && !next.preview.segments.length) error('No walls detected. Add more samples.');
                }
            } catch (cause) {
                if (signal.aborted) return;
                if (cause.status) { pending = null; historyAction = null; }
                if (cause.status === 409) { undo.length = redo.length = 0; state = null; busy = false; await load(); }
                else if (cause.status && state) accept(state);
                error(cause.message || 'Could not save wall training.');
            } finally { if (!signal.aborted) { busy = false; render(); } }
        }
        function command(action, data = {}) {
            if (!state || busy || pending) return;
            void send({ action, ...data, version: state.version, source: state.source, request_id: crypto.randomUUID() });
        }
        function restoreHistory(direction) {
            const entries = direction === 'undo' ? undo : redo;
            if (!state || busy || pending || stroke || preview || !entries.length) return;
            historyAction = direction;
            command('restore', { edit: entries.at(-1) });
        }
        $('[data-training-undo]').addEventListener('click', () => restoreHistory('undo'), { signal });
        $('[data-training-redo]').addEventListener('click', () => restoreHistory('redo'), { signal });
        function point(event) {
            const v = view(), rect = surface.getBoundingClientRect();
            if (!v) return null;
            return [Math.floor((event.clientX - rect.left - v.x) / v.scale), Math.floor((event.clientY - rect.top - v.y) / v.scale)];
        }
        function inside(p) { return p && p[0] >= 0 && p[1] >= 0 && p[0] < state.width && p[1] < state.height; }
        function start(p, pointerId) {
            stroke = { points: [], shape: activeShape(), diameter: sizes[sizeKey()],
                label: label === 'remove' ? 0 : label === 'ignore' ? 3 : label === 'wall' ? 2 : 1, partition: state.partition || 'train', pointerId };
            draftContext.clearRect(0, 0, draft.width, draft.height); draftContext.drawImage(mask, 0, 0);
            extend(p, true); render();
        }
        function drawShape(hover) {
            const points = hover ? [...stroke.points, hover] : stroke.points;
            draftContext.clearRect(0, 0, draft.width, draft.height); draftContext.drawImage(mask, 0, 0);
            draftContext.save(); draftContext.globalCompositeOperation = stroke.label ? 'source-over' : 'destination-out';
            draftContext.strokeStyle = draftContext.fillStyle = stroke.label === 3 ? '#ad8aff' : stroke.label === 2 ? '#50e1a0' : '#ff7785';
            draftContext.beginPath();
            if (stroke.shape === 'rectangle') {
                const [a, b = a] = points;
                draftContext.rect(Math.min(a[0],b[0]), Math.min(a[1],b[1]), Math.abs(a[0]-b[0])+1, Math.abs(a[1]-b[1])+1);
                draftContext.fill();
            } else {
                draftContext.moveTo(...points[0]);
                for (const p of points.slice(1)) draftContext.lineTo(...p);
                if (stroke.shape === 'polygon' && points.length >= 3) { draftContext.closePath(); draftContext.fill(); }
                else { draftContext.lineWidth = stroke.shape === 'line' ? stroke.diameter : 1; draftContext.lineCap = 'round'; draftContext.stroke(); }
            }
            draftContext.restore(); queue();
        }
        function extend(p, commit = false) {
            if (!inside(p) || !stroke) return;
            cursor = p;
            const last = stroke.points.at(-1);
            if (stroke.shape === 'polygon') {
                if (commit && (!last || p.some((v,i) => v !== last[i]))) {
                    if (stroke.points.length >= 256) { error('Too many polygon points. Finish or cancel the shape.'); return; }
                    stroke.points.push(p);
                }
                drawShape(commit ? null : p); return;
            }
            if (last && p.every((v, i) => v === last[i])) return;
            if (stroke.shape !== 'brush') {
                stroke.points = stroke.points.length ? [stroke.points[0], p] : [p];
                drawShape(); return;
            }
            if (stroke.points.length >= 2048) { cancel(); error('This stroke is too long. Paint shorter strokes.'); return; }
            stroke.points.push(p);
            draftContext.save(); draftContext.globalCompositeOperation = stroke.label ? 'source-over' : 'destination-out';
            draftContext.strokeStyle = draftContext.fillStyle = stroke.label === 3 ? '#ad8aff' : stroke.label === 2 ? '#50e1a0' : '#ff7785';
            draftContext.lineWidth = stroke.diameter; draftContext.lineCap = 'round';
            if (last) { draftContext.beginPath(); draftContext.moveTo(...last); draftContext.lineTo(...p); draftContext.stroke(); }
            draftContext.beginPath(); draftContext.arc(...p, stroke.diameter / 2, 0, Math.PI * 2); draftContext.fill();
            draftContext.restore(); queue();
        }
        function cancel() {
            const id = stroke?.pointerId; stroke = null;
            if (id != null && canvas.hasPointerCapture(id)) canvas.releasePointerCapture(id);
            render();
        }
        function finish() {
            if (!stroke) return;
            const { pointerId, ...payload } = stroke;
            if (payload.shape !== 'brush' && (payload.points.length < (payload.shape === 'polygon' ? 3 : 2)
                || payload.shape === 'rectangle' && payload.points[0].some((v,i) => v === payload.points[1][i]))) { cancel(); return; }
            if (payload.shape === 'polygon') drawShape();
            // Keep the local paint visible while its acknowledgement is pending.
            maskContext.clearRect(0, 0, mask.width, mask.height); maskContext.drawImage(draft, 0, 0);
            cancel(); command('paint', payload);
        }
        const stop = event => { event.preventDefault(); event.stopImmediatePropagation(); };
        document.addEventListener('pointerdown', event => {
            if (event.target !== canvas || event.button !== 0) return;
            stop(event); canvas.focus({ preventScroll: true });
            const p = point(event);
            if (!state || busy || pending || preview || !inside(p)) return;
            if (stroke?.shape === 'polygon') {
                if (stroke.points.length >= 3 && Math.hypot(p[0]-stroke.points[0][0], p[1]-stroke.points[0][1]) * view().scale <= 6) finish();
                else extend(p, true);
                return;
            }
            if (stroke) return;
            if (activeShape() === 'polygon') start(p, null);
            else { canvas.setPointerCapture(event.pointerId); start(p, event.pointerId); }
        }, { capture: true, signal });
        document.addEventListener('pointermove', event => {
            if (stroke?.shape === 'polygon' && event.target === canvas) { stop(event); extend(point(event)); }
            else if (stroke?.pointerId === event.pointerId) { stop(event); extend(point(event)); }
            else if (event.target === canvas && !event.buttons) { cursor = point(event); queueCursor(); }
        }, { capture: true, signal });
        document.addEventListener('pointerup', event => {
            if (stroke?.pointerId !== event.pointerId) return;
            stop(event); extend(point(event)); finish();
        }, { capture: true, signal });
        canvas.addEventListener('pointercancel', cancel, { signal });
        canvas.addEventListener('lostpointercapture', () => { if (stroke?.pointerId != null) cancel(); }, { signal });
        canvas.addEventListener('pointerleave', () => { if (!stroke) { cursor = null; queueCursor(); } }, { signal });
        canvas.addEventListener('click', stop, { signal });
        canvas.addEventListener('dblclick', event => { stop(event); if (stroke?.shape === 'polygon') finish(); }, { signal });
        canvas.addEventListener('contextmenu', stop, { signal });
        canvas.addEventListener('wheel', event => { if (stroke) stop(event); }, { passive: false, signal });
        canvas.addEventListener('keydown', event => {
            if (stroke?.shape === 'polygon') {
                if (event.key === 'Enter') { stop(event); finish(); }
                else if (event.key === 'Backspace') { stop(event); stroke.points.pop(); if (!stroke.points.length) cancel(); else drawShape(); }
                return;
            }
            if (!state || busy || pending || stroke || preview || activeShape() !== 'brush') return;
            const step = Number($('[data-training-size]').value), moves = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
            if (!inside(cursor)) cursor = [Math.floor(state.width / 2), Math.floor(state.height / 2)];
            if (moves[event.key]) {
                stop(event); cursor = cursor.map((v, i) => Math.max(0, Math.min((i ? state.height : state.width) - 1, v + moves[event.key][i]))); queueCursor();
            } else if (['Enter', ' ', 'Delete', 'Backspace'].includes(event.key)) {
                stop(event);
                const erase = ['Delete', 'Backspace'].includes(event.key) || label === 'remove';
                command('paint', { points: [cursor], shape: 'brush', diameter: erase ? sizes.remove : step, label: erase ? 0 : label === 'ignore' ? 3 : label === 'wall' ? 2 : 1,
                    partition: state.partition || 'train' });
            }
        }, { signal });
        // Block board gesture starts, but let the shared window receive drag moves
        // and releases on document, including when the pointer stays over its header.
        for (const name of ['pointerdown', 'click', 'dblclick', 'wheel', 'keydown'])
            panel.addEventListener(name, event => event.stopPropagation(), { signal });
        function choose(value) {
            if (stroke || preview) return;
            label = value;
            for (const el of panel.querySelectorAll('[data-training-label]'))
                el.setAttribute('aria-pressed', String(el.dataset.trainingLabel === label));
            canvas.focus({ preventScroll: true }); render();
        }
        for (const el of panel.querySelectorAll('[data-training-label]')) el.addEventListener('click', () => choose(el.dataset.trainingLabel), { signal });
        document.addEventListener('keydown', event => {
            if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.isComposing || preview || stroke
                || event.target.closest?.('input:not([type=range]),textarea,select,[contenteditable]:not([contenteditable=false])')
                || event.target.closest?.('[role=dialog]') && !panel.contains(event.target)
                || [...document.querySelectorAll('[aria-modal=true]')].some(el => !el.closest('[hidden],[inert]') && el.getClientRects().length)) return;
            const key = event.key.toLowerCase(), classes = { w: 'wall', g: 'other', e: 'remove', i: 'ignore' };
            if (classes[key]) { stop(event); choose(classes[key]); }
            else if (['a', 'd', '-', '+', '='].includes(key)) {
                stop(event);
                const slider = $('[data-training-size]');
                slider.value = Math.max(1, Math.min(64, Number(slider.value) + (['d', '+', '='].includes(key) ? 1 : -1)));
                updateSize();
            }
        }, { capture: true, signal });
        function updateSize() {
            sizes[sizeKey()] = Number($('[data-training-size]').value);
            $('[data-training-size-value]').textContent = t('{0} px', [translator.number(sizes[sizeKey()])]); queueCursor();
        }
        $('[data-training-size]').addEventListener('input', updateSize, { signal });
        $('[data-training-shape]').addEventListener('change', event => {
            if (label === 'remove') { render(); return; }
            const nextShape = event.target.value;
            cancel(); shape = nextShape; error(); render(); canvas.focus({ preventScroll: true });
        }, { signal });
        $('[data-training-detect]').addEventListener('click', () => {
            if (pending) void send(pending);
            else if (!state) void load();
            else command('detect', { architecture: $('[data-training-architecture]').value });
        }, { signal });
        $('[data-training-more]').addEventListener('click', () => { preview = null; error(); render(); canvas.focus({ preventScroll: true }); }, { signal });
        $('[data-training-refine]').addEventListener('click', () => {
            if (pending) void send(pending); else command('refine', { token: preview.token });
        }, { signal });
        $('[data-training-confirm]').addEventListener('click', () => {
            if (pending) void send(pending); else command('confirm', { token: preview.token });
        }, { signal });
        const resize = new ResizeObserver(queue); resize.observe(surface);
        const layerObserver = new MutationObserver(() => { if (root.dataset.tableLayer !== 'walls') close(); });
        layerObserver.observe(root, { attributes: true, attributeFilter: ['data-table-layer'] });
        window.addEventListener('gravewright:map-viewport', queue, { signal });
        window.addEventListener('blur', () => { if (stroke) cancel(); }, { signal });
        const stopTranslation = translator.onChange(translate);
        button?.setAttribute('aria-pressed', 'true'); button?.classList.add('game-dock__item--on');
        translate(); void load(); canvas.focus({ preventScroll: true });
    }
    document.addEventListener('click', event => {
        const tool = event.target.closest?.('[data-dock-tool]');
        if (!tool) return;
        if (tool.dataset.dockTool !== 'wall-training') { current?.close(); return; }
        event.preventDefault(); event.stopImmediatePropagation();
        if (current) current.close(); else open();
    }, true);
    window.addEventListener('gravewright:module-scene', () => {
        if (current && current.sceneId !== window.gravewrightMaps?.current?.id) current.close();
    });
    window.addEventListener('pagehide', () => current?.close());
}
