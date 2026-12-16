// Shared floating-window movement, focus and per-member layout preferences.
(async () => {
const { mountWindowFrame, unmountWindowFrame, windowSurfaces } = await import('./window-frame.js');
const cleanups = new WeakMap(), windows = new Set(), mounted = new Set();
const restoredWindows = new WeakSet(), initialStyles = new WeakMap();
const table = document.querySelector('#table-workspace');
const scope = table?.dataset.profileId && table?.dataset.tableId
    ? `gravewright.windows.v1.${table.dataset.profileId}.${table.dataset.tableId}` : null;
let layouts = new Map();
try { if (scope) layouts = new Map(JSON.parse(localStorage.getItem(scope) || '[]')); } catch { }
const visible = element => element.isConnected && !element.hidden && element.getClientRects().length > 0;
const minimized = element => element.hasAttribute('data-window-minimized') || [...element.classList].some(name => name.endsWith('--minimized'));
function mount(element) {
    mountWindowFrame(element);
    const doc = element.ownerDocument, view = doc.defaultView;
    const originalZ = element.style.zIndex;
    const key = element.dataset.windowKey || element.id || [...element.classList].filter(name => !name.startsWith('gw-') && !name.includes('--')).join('.');
    const entry = { element, base: Number.parseInt(view.getComputedStyle(element).zIndex) || 7 };
    windows.add(entry);
    const initial = initialStyles.get(element) || Object.fromEntries(['position','width','height','left','top','right','bottom','transform'].map(name => [name, element.style[name]]));
    initialStyles.set(element, initial);
    const contentHeight = element.dataset.windowSizing === 'content';
    let seen = restoredWindows.has(element), wasVisible = false, wasMinimized = minimized(element), resizing = false, saveTimer = 0;
    function raise() {
        if (!visible(element) || element.hasAttribute('data-classic-docked')) return;
        windows.delete(entry); windows.add(entry);
        const peers = [...windows].filter(row => row.element.ownerDocument === doc && row.base === entry.base && visible(row.element));
        for (const [index, peer] of peers.entries()) {
            peer.element.classList.toggle('gw-window--focused', peer === entry);
            peer.element.style.zIndex = String(peer.base + index);
        }
    }
    function topBoundary() {
        const selector = element.dataset.windowTopBoundary;
        const boundary = selector && doc.querySelector(selector);
        const top = boundary && visible(boundary) ? Math.max(8, boundary.getBoundingClientRect().bottom + 8) : 8;
        return Math.min(top, Math.max(8, view.innerHeight - 55));
    }
    function automaticHeight() {
        if (contentHeight) return true;
        if (element.style.height) return false;
        const style = view.getComputedStyle(element);
        // Removing bottom positioning while dragging must not collapse a panel
        // whose viewport was sized by its top and bottom anchors.
        return !style.bottom || style.bottom === 'auto' || style.top === 'auto';
    }
    function place(value) {
        if (!value || !['x','y','width','height'].every(name => Number.isFinite(value[name])) || value.width < 80 || value.height < 30) return;
        const autoHeight = contentHeight || value.autoHeight === true && automaticHeight();
        if (autoHeight) {
            element.style.height = contentHeight ? '' : initial.height;
            if (contentHeight) element.style.width = `${Math.min(value.width, view.innerWidth - 16)}px`;
            value = {...value, height:element.getBoundingClientRect().height};
        }
        const top = topBoundary();
        const width = Math.min(value.width, view.innerWidth - 16), height = Math.min(value.height, view.innerHeight - top - 8);
        Object.assign(element.style, {position:'fixed',width:`${width}px`,height:contentHeight ? '' : autoHeight && value.height <= height ? initial.height : `${height}px`,
            left:`${Math.max(8, Math.min(value.x, view.innerWidth - width - 8))}px`,
            top:`${Math.max(top, Math.min(value.y, view.innerHeight - height - 8))}px`,right:'auto',bottom:'auto',transform:'none'});
    }
    function save() {
        if (element.hasAttribute('data-classic-docked') || !scope || !key || element.ownerDocument !== document || !visible(element) || minimized(element)) return;
        const box = element.getBoundingClientRect();
        layouts.delete(key); layouts.set(key, {x:box.left,y:box.top,width:box.width,height:box.height,autoHeight:automaticHeight(),sizingVersion:2});
        while (layouts.size > 100) layouts.delete(layouts.keys().next().value);
        try { localStorage.setItem(scope, JSON.stringify([...layouts])); } catch { }
    }
    function restore() {
        if (element.hasAttribute('data-classic-docked')) return;
        const isMinimized = minimized(element);
        if (wasMinimized && !isMinimized) save();
        wasMinimized = isMinimized;
        const on = visible(element);
        if (on && !wasVisible) {
            if (!seen && layouts.has(key)) {
                let value = layouts.get(key);
                // The first automatic-height implementation saved collapsed table
                // panels. Repair those records once, preserving their width and
                // position. Later manual resizes are respected, even when small.
                if (element.classList.contains('game-panel') && !automaticHeight()
                    && value?.sizingVersion !== 2 && Object.hasOwn(value || {}, 'autoHeight')) {
                    const height = Math.max(value.height, element.getBoundingClientRect().height);
                    value = {...value, height, autoHeight:false, sizingVersion:2};
                    layouts.set(key, value);
                    try { if (scope) localStorage.setItem(scope, JSON.stringify([...layouts])); } catch {}
                }
                place(value);
            }
            if (element.dataset.windowTopBoundary && !isMinimized && element.getBoundingClientRect().top < topBoundary())
                element.style.top = `${topBoundary()}px`;
            seen = true; restoredWindows.add(element); raise();
        }
        wasVisible = on;
    }
    element.classList.add('gw-movable-resizable');
    const handle = element.querySelector('[data-move-handle]') ?? element.querySelector('header') ?? element;
    handle.classList.add('gw-move-handle');
    let stopDrag = () => {};
    const pointerDown = event => {
        if (element.hasAttribute('data-classic-docked') || event.button !== 0 || event.target.closest('button,input,select,textarea,a,[data-no-move]')) return;
        stopDrag();
        const bounds = element.getBoundingClientRect(), offsetX = event.clientX - bounds.left, offsetY = event.clientY - bounds.top;
        if (minimized(element)) Object.assign(element.style, {position:'fixed',left:`${bounds.left}px`,top:`${bounds.top}px`,right:'auto',bottom:'auto',transform:'none'});
        else place({x:bounds.left,y:bounds.top,width:bounds.width,height:bounds.height,autoHeight:automaticHeight()});
        const move = next => {
            if (next.pointerId !== event.pointerId) return;
            element.style.left = `${Math.min(view.innerWidth - 55, Math.max(55 - element.offsetWidth, next.clientX - offsetX))}px`;
            const top = element.dataset.windowTopBoundary ? topBoundary() : 0;
            element.style.top = `${Math.max(top, Math.min(view.innerHeight - 55, next.clientY - offsetY))}px`;
        };
        const up = () => {
            doc.removeEventListener('pointermove', move); doc.removeEventListener('pointerup', up); doc.removeEventListener('pointercancel', up); view.removeEventListener('blur', up);
            handle.classList.remove('gw-move-handle--active'); stopDrag = () => {}; save();
        };
        handle.classList.add('gw-move-handle--active');
        doc.addEventListener('pointermove', move); doc.addEventListener('pointerup', up); doc.addEventListener('pointercancel', up); view.addEventListener('blur', up);
        stopDrag = up; event.preventDefault();
    };
    const resize = () => { if (!element.hasAttribute('data-classic-docked') && visible(element) && !minimized(element)) { const box = element.getBoundingClientRect(); place({x:box.x,y:box.y,width:box.width,height:box.height,autoHeight:automaticHeight()}); } };
    const beginResize = event => { const box = element.getBoundingClientRect(); resizing = event.button === 0 && event.clientX >= box.right - 20 && event.clientY >= box.bottom - 20; };
    const endResize = () => { if (resizing) { resizing = false; clearTimeout(saveTimer); saveTimer = setTimeout(save, 0); } };
    const observer = new ResizeObserver(() => {
        if (resizing) { clearTimeout(saveTimer); saveTimer = setTimeout(save, 150); }
        restore();
        if (contentHeight && element.getBoundingClientRect().bottom > view.innerHeight - 8) resize();
    });
    observer.observe(element);
    const visibility = new MutationObserver(restore);
    visibility.observe(element, {attributes:true,attributeFilter:['hidden','style','class','data-window-minimized']});
    const reset = () => {
        layouts.delete(key);
        try { if (scope) localStorage.setItem(scope, JSON.stringify([...layouts])); } catch {}
        Object.assign(element.style, initial);
        const box = element.getBoundingClientRect();
        if (box.width > view.innerWidth - 16 || box.height > view.innerHeight - topBoundary() - 8) resize();
        else if (box.top < topBoundary()) element.style.top = `${topBoundary()}px`;
    };
    element.addEventListener('gravewright:window-reset', reset);
    element.addEventListener('pointerdown', raise, true); element.addEventListener('focusin', raise); element.addEventListener('pointerdown', beginResize);
    handle.addEventListener('pointerdown', pointerDown); doc.addEventListener('pointerup', endResize); view.addEventListener('resize', resize);
    restore();
    cleanups.set(element, () => {
        stopDrag(); clearTimeout(saveTimer); observer.disconnect(); visibility.disconnect(); windows.delete(entry);
        element.removeEventListener('gravewright:window-reset', reset);
        element.style.zIndex=originalZ; element.classList.remove('gw-window--focused'); element.removeEventListener('pointerdown',raise,true); element.removeEventListener('focusin',raise); element.removeEventListener('pointerdown',beginResize);
        handle.removeEventListener('pointerdown',pointerDown); doc.removeEventListener('pointerup',endResize); view.removeEventListener('resize',resize);
    });
}
function syncWindows() {
    for (const element of mounted) if (!element.isConnected || element.ownerDocument !== document) { cleanups.get(element)?.(); cleanups.delete(element); mounted.delete(element); if (!element.isConnected) unmountWindowFrame(element); }
    document.querySelectorAll(windowSurfaces).forEach(element => { if (!mounted.has(element)) { mount(element); mounted.add(element); } });
}
new MutationObserver(syncWindows).observe(document.documentElement,{childList:true,subtree:true});
syncWindows();
})();
