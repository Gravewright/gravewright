import { text as gwText } from '../../../shared/config/i18n/text.js';
import { textFontFamily, textLayout } from '../model/drawing.js';
import { registerEscapeClose } from '/static/gravewright_web/escape.js';

const clamp = (value, min, max) => Math.max(min, Math.min(max, value));
const clone = row => ({ ...row, points: row.points.map(point => ({ ...point })) });

/** A local editing session; the workspace owns permissions, persistence and undo. */
export function openTextEditor({ row, viewport, onCommit, onCancel, onPreview = () => {} }) {
    let value = clone(row), disposed = false, composing = false, drag;
    value.textWidth = value.textWidth > 0 ? value.textWidth : (value.text ? 0 : 280);
    if (!value.textOutline || value.textOutline === 'none') value.textOutline = '#10151b';
    const previousFocus = document.activeElement, abort = new AbortController();
    const listen = (target, type, callback, options = {}) => target.addEventListener(type, callback, { ...options, signal: abort.signal });
    const element = (tag, className, text) => {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    };
    const wrapper = element('div', 'drawing-text-editor');
    const stopEscape = registerEscapeClose(wrapper, cancel);
    wrapper.setAttribute('role', 'group');
    wrapper.setAttribute('aria-label', gwText('Edit text on map'));
    const frame = element('div', 'drawing-text-editor__frame');
    const textarea = element('textarea', 'drawing-text-editor__input');
    textarea.setAttribute('aria-label', gwText('Text on map'));
    textarea.placeholder = gwText('Type on the map…');
    textarea.maxLength = 1000;
    textarea.spellcheck = true;
    textarea.value = value.text || '';
    textarea.wrap = 'soft';
    frame.append(textarea);
    const toolbar = element('div', 'drawing-text-editor__toolbar');
    toolbar.setAttribute('role', 'toolbar');
    toolbar.setAttribute('aria-label', gwText('Text formatting'));
    const main = element('div', 'drawing-text-editor__main');
    const extra = element('details', 'drawing-text-editor__extra');
    extra.append(element('summary', '', gwText('Outline and background')));
    const extraFields = element('div', 'drawing-text-editor__fields');
    extra.append(extraFields);
    const controls = new Map();
    function field(parent, title, key, type, options = {}) {
        const label = element('label', 'drawing-text-editor__field');
        label.append(element('span', '', gwText(title)));
        const control = element(type === 'select' ? 'select' : 'input');
        control.setAttribute('aria-label', gwText(title));
        if (type === 'select') {
            for (const [id, text] of options.choices) {
                const option = element('option', '', gwText(text));
                option.value = id;
                control.append(option);
            }
        } else {
            control.type = type;
            for (const name of ['min', 'max', 'step']) if (options[name] !== undefined) control[name] = String(options[name]);
        }
        const initial = value[key] ?? options.default ?? '';
        control.value = type === 'color' && !/^#[\da-f]{6}$/i.test(initial) ? options.default : initial;
        listen(control, 'input', () => {
            if (type === 'number' || type === 'range') {
                if (control.value === '' || !Number.isFinite(control.valueAsNumber)) return;
                value[key] = clamp(control.valueAsNumber, options.min, options.max);
            } else value[key] = control.value;
            render();
            onPreview(clone(value));
        });
        listen(control, 'change', () => { control.value = value[key]; });
        label.append(control);
        parent.append(label);
        controls.set(key, control);
        return control;
    }
    field(main, 'Font', 'fontFamily', 'select', { default: 'sans-serif', choices: [['sans-serif', 'Sans serif'], ['serif', 'Serif'], ['monospace', 'Monospace']] });
    field(main, 'Size', 'fontSize', 'number', { min: 8, max: 144, step: 1, default: 21 });
    field(main, 'Text color', 'color', 'color', { default: '#e1b466' });
    function button(parent, title, label, callback, className = '') {
        const node = element('button', className, label);
        node.type = 'button';
        node.title = gwText(title);
        node.setAttribute('aria-label', gwText(title));
        listen(node, 'click', callback);
        parent.append(node);
        return node;
    }
    const styles = element('div', 'drawing-text-editor__styles');
    const toggles = [];
    for (const [title, label, key, active] of [['Bold', 'B', 'fontWeight', 'bold'], ['Italic', 'I', 'fontStyle', 'italic']]) {
        const node = button(styles, title, label, () => {
            value[key] = value[key] === active ? 'normal' : active;
            render();
            onPreview(clone(value));
        });
        node.style[key] = active;
        toggles.push([node, key, active]);
    }
    main.append(styles);
    field(main, 'Alignment', 'textAlign', 'select', { default: 'left', choices: [['left', 'Left'], ['center', 'Center'], ['right', 'Right']] });
    const textWidth = field(extraFields, 'Text width', 'textWidth', 'number', { min: 0, max: 4000, step: 1 });
    textWidth.title = gwText('0: automatic');
    textWidth.placeholder = gwText('0: automatic');
    field(extraFields, 'Rotation', 'rotation', 'number', { min: -36000, max: 36000, step: 1, default: 0 });
    field(extraFields, 'Text opacity', 'opacity', 'range', { min: .05, max: 1, step: .05, default: 1 });
    field(extraFields, 'Outline color', 'textOutline', 'color', { default: '#10151b' });
    field(extraFields, 'Outline width', 'textOutlineWidth', 'number', { min: 0, max: 12, step: .5, default: 0 });
    const backgroundLabel = element('label', 'drawing-text-editor__check');
    const backgroundEnabled = element('input');
    backgroundEnabled.type = 'checkbox';
    backgroundEnabled.checked = !!value.textBackground && value.textBackground !== 'none';
    backgroundLabel.append(backgroundEnabled, document.createTextNode(gwText('Text background')));
    extraFields.append(backgroundLabel);
    const background = field(extraFields, 'Background color', 'textBackground', 'color', { default: '#10151b' });
    if (!backgroundEnabled.checked) background.value = '#10151b';
    background.disabled = !backgroundEnabled.checked;
    listen(backgroundEnabled, 'change', () => {
        value.textBackground = backgroundEnabled.checked ? background.value : 'none';
        background.disabled = !backgroundEnabled.checked;
        render();
        onPreview(clone(value));
    });
    field(extraFields, 'Background opacity', 'textBackgroundOpacity', 'range', { min: 0, max: 1, step: .05, default: .7 });
    const actions = element('div', 'drawing-text-editor__actions');
    button(actions, 'Cancel text edit', gwText('Cancel'), cancel);
    const apply = button(actions, 'Apply text', gwText('Apply text'), commit, 'drawing-text-editor__apply');
    const hint = element('p', 'drawing-text-editor__hint', gwText('Enter: new line · Ctrl+Enter: apply · Esc: cancel'));
    toolbar.append(main, extra, actions, hint);
    wrapper.append(frame, toolbar);
    const handles = new Map();
    for (const [kind, title, glyph] of [['move', 'Move text', '↔'], ['resize', 'Resize text width', '↔'], ['rotate', 'Rotate text', '↻']]) {
        const handle = button(wrapper, title, glyph, () => {}, `drawing-text-editor__handle drawing-text-editor__handle--${kind}`);
        listen(handle, 'pointerdown', event => startDrag(event, kind, handle));
        listen(handle, 'pointermove', moveDrag);
        listen(handle, 'pointerup', endDrag);
        listen(handle, 'pointercancel', () => endDrag(undefined, true));
        listen(handle, 'keydown', event => {
            if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
            event.preventDefault();
            const amount = (event.shiftKey ? 10 : 1) * (['ArrowLeft', 'ArrowUp'].includes(event.key) ? -1 : 1);
            if (kind === 'move') value.points[0][event.key === 'ArrowLeft' || event.key === 'ArrowRight' ? 'x' : 'y'] += amount;
            else if (kind === 'resize') {
                value.textWidth = clamp(textLayout(value).width + amount, 40, 4000);
                controls.get('textWidth').value = value.textWidth;
            } else {
                value.rotation = clamp((value.rotation || 0) + amount, -36000, 36000);
                controls.get('rotation').value = value.rotation;
            }
            render();
            onPreview(clone(value));
        });
        handles.set(kind, handle);
    }
    document.body.append(wrapper);

    function render() {
        if (disposed) return;
        const layout = textLayout(value);
        textarea.wrap = value.textWidth > 0 ? 'soft' : 'off';
        Object.assign(textarea.style, {
            fontFamily: textFontFamily(value), fontSize: `${value.fontSize}px`,
            lineHeight: `${layout.lineHeight}px`, fontWeight: value.fontWeight || 'normal',
            fontStyle: value.fontStyle || 'normal', textAlign: value.textAlign || 'left', color: value.color,
            caretColor: value.color, width: `${value.textWidth > 0 ? layout.width : Math.ceil(layout.width) + 1}px`,
            whiteSpace: value.textWidth > 0 ? 'pre-wrap' : 'pre',
            height: `${Math.max(layout.lineHeight, layout.height)}px`,
            opacity: value.opacity ?? 1,
            webkitTextStroke: `${value.textOutlineWidth || 0}px ${value.textOutline || '#10151b'}`,
        });
        const bg = value.textBackground && value.textBackground !== 'none' ? value.textBackground : 'transparent';
        frame.style.setProperty('--drawing-text-background', bg);
        frame.style.setProperty('--drawing-text-background-opacity', (value.textBackgroundOpacity ?? .7) * (value.opacity ?? 1));
        for (const [node, key, active] of toggles) node.setAttribute('aria-pressed', String(value[key] === active));
        apply.disabled = !value.text?.trim();
        updateViewport();
    }
    function updateViewport() {
        if (disposed) return;
        const view = viewport(), scale = Math.max(.001, view.scale);
        const origin = { x: (view.left || 0) + view.x + value.points[0].x * scale, y: (view.top || 0) + view.y + value.points[0].y * scale };
        const rotation = (value.rotation || 0) * Math.PI / 180, layout = textLayout(value);
        const screen = (x, y) => ({ x: origin.x + (x * Math.cos(rotation) - y * Math.sin(rotation)) * scale, y: origin.y + (x * Math.sin(rotation) + y * Math.cos(rotation)) * scale });
        Object.assign(frame.style, { left: `${origin.x}px`, top: `${origin.y}px`, transform: `rotate(${value.rotation || 0}deg) scale(${scale})` });
        const w = layout.width, h = Math.max(layout.lineHeight, layout.height);
        const corners = [screen(0, 0), screen(w, 0), screen(0, h), screen(w, h)];
        const visual = window.visualViewport;
        const left = visual?.offsetLeft || 0, top = visual?.offsetTop || 0;
        const right = left + (visual?.width || window.innerWidth), bottom = top + (visual?.height || window.innerHeight);
        for (const [kind, position] of [['move', screen(0, 0)], ['rotate', screen(w, 0)], ['resize', screen(w, h)]]) {
            const handle = handles.get(kind);
            handle.style.left = `${clamp(position.x - 14, left + 8, Math.max(left + 8, right - 36))}px`;
            handle.style.top = `${clamp(position.y - (kind === 'resize' ? 0 : 28), top + 40, Math.max(top + 40, bottom - 36))}px`;
        }
        const bar = toolbar.getBoundingClientRect();
        const minX = Math.min(...corners.map(p => p.x)), minY = Math.min(...corners.map(p => p.y)), maxY = Math.max(...corners.map(p => p.y));
        const above = minY - bar.height - 38;
        toolbar.style.left = `${clamp(minX, left + 8, Math.max(left + 8, right - bar.width - 8))}px`;
        toolbar.style.top = `${clamp(above >= top + 40 ? above : maxY + 34, top + 40, Math.max(top + 40, bottom - bar.height - 8))}px`;
    }
    function startDrag(event, kind, handle) {
        if (event.button !== 0) return;
        event.preventDefault();
        event.stopPropagation();
        drag = { kind, handle, pointer: event.pointerId, x: event.clientX, y: event.clientY, before: clone(value) };
        handle.setPointerCapture(event.pointerId);
    }
    function moveDrag(event) {
        if (!drag || event.pointerId !== drag.pointer) return;
        const view = viewport(), scale = Math.max(.001, view.scale), before = drag.before;
        const dx = (event.clientX - drag.x) / scale, dy = (event.clientY - drag.y) / scale;
        if (drag.kind === 'move') value.points[0] = { x: before.points[0].x + dx, y: before.points[0].y + dy };
        else if (drag.kind === 'resize') {
            const angle = (before.rotation || 0) * Math.PI / 180;
            value.textWidth = Math.round(clamp(textLayout(before).width + dx * Math.cos(angle) + dy * Math.sin(angle), 40, 4000));
            controls.get('textWidth').value = value.textWidth;
        } else {
            const x = (view.left || 0) + view.x + before.points[0].x * scale, y = (view.top || 0) + view.y + before.points[0].y * scale;
            const from = Math.atan2(drag.y - y, drag.x - x), to = Math.atan2(event.clientY - y, event.clientX - x);
            value.rotation = Math.round(clamp((before.rotation || 0) + (to - from) * 180 / Math.PI, -36000, 36000));
            if (event.shiftKey) value.rotation = Math.round(value.rotation / 15) * 15;
            controls.get('rotation').value = value.rotation;
        }
        render();
        onPreview(clone(value));
    }
    function endDrag(event, cancelled = false) {
        if (!drag || (event && event.pointerId !== drag.pointer)) return;
        if (cancelled) value = drag.before;
        controls.get('textWidth').value = value.textWidth;
        controls.get('rotation').value = value.rotation || 0;
        const previous = drag;
        drag = undefined;
        if (previous.handle.hasPointerCapture(previous.pointer)) previous.handle.releasePointerCapture(previous.pointer);
        render();
        onPreview(clone(value));
    }
    function destroy() {
        if (disposed) return;
        disposed = true;
        stopEscape();
        abort.abort();
        observer.disconnect();
        const restore = wrapper.contains(document.activeElement);
        wrapper.remove();
        if (restore && previousFocus?.isConnected) previousFocus.focus({ preventScroll: true });
    }
    function commit() {
        if (disposed || composing) return;
        const result = clone(value);
        destroy();
        if (result.text?.trim()) onCommit(result);
        else onCancel();
    }
    function cancel() { if (!disposed) { destroy(); onCancel(); } }
    listen(textarea, 'compositionstart', () => { composing = true; });
    listen(textarea, 'compositionend', () => { composing = false; });
    listen(textarea, 'input', () => {
        value.text = textarea.value.slice(0, 1000);
        render();
        onPreview(clone(value));
    });
    listen(window, 'keydown', event => {
        if (!wrapper.contains(document.activeElement) || composing || event.isComposing) return;
        if (event.key === 'Escape' || (event.key === 'Enter' && (event.ctrlKey || event.metaKey))) {
            event.preventDefault();
            event.stopImmediatePropagation();
            if (event.key === 'Escape') cancel(); else commit();
        }
    }, { capture: true });
    listen(document, 'pointerdown', event => {
        if (!wrapper.contains(event.target) && !event.target.closest?.('.drawing-paint') && !drag) commit();
    }, { capture: true });
    listen(extra, 'toggle', updateViewport);
    listen(window, 'resize', updateViewport);
    if (window.visualViewport) {
        listen(window.visualViewport, 'resize', updateViewport);
        listen(window.visualViewport, 'scroll', updateViewport);
    }
    const observer = new ResizeObserver(updateViewport);
    observer.observe(toolbar);
    render();
    textarea.focus({ preventScroll: true });
    textarea.setSelectionRange(textarea.value.length, textarea.value.length);
    return { destroy, updateViewport, commit, cancel };
}
