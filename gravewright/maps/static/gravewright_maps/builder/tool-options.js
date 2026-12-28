import { createPanelLayout } from './panel-layout.js';

/** Essential controls first; optional settings and independently folding panels. */
export function createToolOptions(root, parentSignal, t, onLayoutChange = () => {}) {
    const lifetime = new AbortController();
    const signal = lifetime.signal;
    const abort = () => lifetime.abort();
    if (parentSignal.aborted) abort(); else parentSignal.addEventListener('abort', abort, { once: true });
    const query = selector => root.querySelector(selector);
    const bar = query('[data-builder-tool-options]');
    const primary = query('.map-builder__tool-options');
    const panel = query('[data-builder-options-panel]');
    const body = query('[data-builder-options-body]');
    const toggle = query('[data-builder-options-toggle]');
    const closeButton = query('[data-builder-options-close]');
    const desktop = matchMedia('(min-width: 1101px)');
    const originals = [], sliders = [], generated = [], originalAttributes = [];
    const remember = (node, names) => names.forEach(name => originalAttributes.push([node, name, node.getAttribute(name)]));
    remember(panel, ['hidden']); remember(toggle, ['aria-expanded', 'aria-label', 'title']);
    remember(closeButton, ['aria-label', 'title']);
    remember(query('[data-builder-tool-heading-slot] > small'), ['hidden']);
    const originallyCollapsed = root.classList.contains('is-tools-collapsed');
    const move = (node, destination, prepend = false) => {
        if (!node) return;
        const marker = document.createComment('Tool control location');
        node.before(marker); originals.push([node, marker]);
        if (prepend) destination.prepend(node); else destination.append(node);
    };
    move(panel, query('.map-builder__body'));
    query('.map-builder__rail').after(panel);
    move(bar, query('.map-builder__workspace'), true);
    move(query('.map-builder__tool-heading'), query('[data-builder-tool-heading-slot]'), true);
    move(query('[data-builder-polygon-actions]'), primary);
    const essential = document.createElement('div');
    essential.className = 'map-builder__essential-settings'; essential.dataset.builderEssentialSettings = '';
    const advanced = document.createElement('details');
    advanced.className = 'map-builder__advanced-settings'; advanced.dataset.builderAdvancedSettings = '';
    const summary = document.createElement('summary'); summary.textContent = t('Advanced settings');
    const advancedBody = document.createElement('div'); advancedBody.className = 'map-builder__advanced-body';
    advanced.append(summary, advancedBody); body.append(essential, advanced); generated.push(essential, advanced);
    for (const selector of ['[data-builder-stamp-size]', '.map-builder__object-size',
        '[data-builder-brush-context=rotation]', '.map-builder__object-placement',
        '[data-builder-brush-context=room]', '[data-builder-brush-context=structure]',
        '[data-builder-tile-tools]', '[data-builder-auto-terrain]', '[data-builder-brush-material-context]', '[data-builder-native-brush]',
        '.map-builder__light-brush', '[data-builder-panel-tool-help]', '[data-builder-selection-label]']) {
        move(query(selector), essential);
    }
    for (const selector of ['.map-builder__brush-fields', '.map-builder__painting-layer', '.map-builder__brush-help']) {
        move(query(selector), advancedBody);
    }
    const lightAdvanced = document.createElement('div');
    lightAdvanced.className = 'map-builder__light-advanced'; lightAdvanced.dataset.builderBrushContext = 'light';
    lightAdvanced.hidden = query('.map-builder__light-brush').hidden;
    advancedBody.prepend(lightAdvanced); generated.push(lightAdvanced);
    for (const key of ['lightAnimation', 'lightAngle', 'lightElevation']) {
        move(query(`[data-builder-brush=${key}]`)?.closest('label'), lightAdvanced);
    }
    // Sliders operate the existing fields, including their validation and persistence.
    for (const [selector, step] of [
        ['[data-builder-brush=floorSize]'], ['[data-builder-object-size]'],
        ['[data-builder-brush=rotation]', '1'], ['[data-builder-terrain-hardness]'],
        ['[data-builder-terrain-intensity]'], ['[data-builder-brush=lightIntensity]'],
        ['[data-builder-brush=lightAngle]','1'], ['[data-builder-brush=lightRotation]','1'],
    ]) {
        const input = query(selector), stepper = input.closest('.map-builder__brush-stepper');
        const host = stepper ? stepper.parentElement : input.closest('label');
        const range = document.createElement('input');
        const label = input.getAttribute('aria-label') || [...host.childNodes]
            .filter(node => node.nodeType === Node.TEXT_NODE).map(node => node.textContent).join('').trim();
        range.type = 'range'; range.dataset.builderRange = input.dataset.builderBrush
            || (input.hasAttribute('data-builder-object-size') ? 'objectSize'
                : input.hasAttribute('data-builder-terrain-hardness') ? 'hardness' : 'intensity');
        range.setAttribute('aria-label', label);
        if (!input.hasAttribute('aria-label')) { remember(input, ['aria-label']); input.setAttribute('aria-label', label); }
        host.classList.add('map-builder__range-setting');
        host.append(range);
        const sync = () => {
            range.min = input.min;
            range.max = range.dataset.builderRange === 'objectSize' ? String(Math.max(20, Number(input.value))) : input.max;
            range.step = step || input.step || '1';
            range.value = input.value; range.disabled = input.disabled;
            const fraction = (Number(range.value) - Number(range.min)) / (Number(range.max) - Number(range.min));
            range.style.setProperty('--range-fill', `${Math.max(0, Math.min(100, fraction * 100))}%`);
        };
        range.addEventListener('input', () => {
            input.value = range.value;
            input.dispatchEvent(new Event('change', { bubbles: true }));
            sync();
        }, { signal });
        input.addEventListener('input', sync, { signal });
        input.addEventListener('change', sync, { signal });
        sliders.push({ range, host, sync }); sync();
    }
    const refresh = () => {
        sliders.forEach(({ sync }) => sync());
        query('[data-builder-tool-heading-slot] > small').hidden = ['select', 'erase', 'pan', 'zoom', 'region'].includes(root.dataset.tool);
    };
    let desktopOpen = !originallyCollapsed, mobileOpen = false;
    const renderVisibility = () => {
        const open = desktop.matches ? desktopOpen : mobileOpen;
        panel.hidden = !open;
        root.classList.toggle('is-tools-collapsed', !open);
        toggle.setAttribute('aria-expanded', String(open));
        const label = t(open ? 'Hide tool settings' : 'Show tool settings');
        toggle.setAttribute('aria-label', label); toggle.title = label;
        closeButton.setAttribute('aria-label', t('Hide tool settings')); closeButton.title = t('Hide tool settings');
    };
    const setOpen = open => {
        if ((desktop.matches ? desktopOpen : mobileOpen) === open) return;
        if (desktop.matches) desktopOpen = open; else mobileOpen = open;
        onLayoutChange();
        renderVisibility();
    };
    const close = (restoreFocus = false) => {
        if (panel.hidden) return;
        if (panel.contains(document.activeElement)) document.activeElement.blur();
        setOpen(false);
        if (restoreFocus) toggle.focus();
    };
    const open = () => {
        setOpen(true);
        refresh(); closeButton.focus();
    };
    const resize = () => {
        if (!desktop.matches && panel.contains(document.activeElement)) mobileOpen = true;
        renderVisibility();
    };
    toggle.addEventListener('click', () => panel.hidden ? open() : close(), { signal });
    closeButton.addEventListener('click', () => close(true), { signal });
    panel.addEventListener('keydown', event => {
        if (event.key !== 'Escape') return;
        event.preventDefault(); event.stopPropagation();
        close(true);
    }, { signal });
    document.addEventListener('pointerdown', event => {
        if (!desktop.matches && !panel.contains(event.target) && !toggle.contains(event.target)) close();
    }, { signal, capture: true });
    document.addEventListener('focusin', event => {
        if (!desktop.matches && !panel.contains(event.target) && !toggle.contains(event.target)) close();
    }, { signal });
    desktop.addEventListener('change', resize, { signal });
    resize();
    const layout = createPanelLayout(root, signal, t, { isOpen: () => !panel.hidden, setOpen, onLayoutChange });
    return { close: () => { if (!desktop.matches) close(); }, refresh, dispose() {
        layout.dispose(); lifetime.abort(); parentSignal.removeEventListener('abort', abort);
        for (const { range, host } of sliders) { range.remove(); host.classList.remove('map-builder__range-setting'); }
        for (const [node, marker] of originals.reverse()) { marker.after(node); marker.remove(); }
        for (const node of generated) node.remove();
        for (const [node, name, value] of originalAttributes.reverse()) {
            if (value === null) node.removeAttribute(name); else node.setAttribute(name, value);
        }
        root.classList.toggle('is-tools-collapsed', originallyCollapsed);
    } };
}
