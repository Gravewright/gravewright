/** Independent side panels and a reversible map-only view. */
export function createPanelLayout(root, signal, t, tools) {
    const query = selector => root.querySelector(selector);
    const libraryToggle = query('[data-builder-library-toggle]');
    const viewport = query('[data-builder-viewport]');
    const generated = [];
    let snapshot = null;
    const button = (attribute, icon) => {
        const node = document.createElement('button');
        node.type = 'button'; node.className = 'map-builder__layout-button';
        node.setAttribute(attribute, '');
        const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        svg.setAttribute('viewBox', '0 0 24 24'); svg.setAttribute('aria-hidden', 'true');
        const path = document.createElementNS(svg.namespaceURI, 'path');
        path.setAttribute('d', icon); svg.append(path); node.append(svg);
        generated.push(node); return node;
    };
    const library = button('data-builder-library-switch', 'M3 3H21V21H3ZM15 3V21');
    library.setAttribute('aria-controls', query('.map-builder__panel').id);
    const map = button('data-builder-map-only', 'M3 9V3H9M15 3H21V9M21 15V21H15M9 21H3V15');
    const back = button('data-builder-return-editor', 'M3 3H21V21H3ZM3 8H21M8 8V21M16 8V21');
    back.classList.add('map-builder__return-editor');
    const backLabel = document.createElement('span'); backLabel.textContent = t('Return to editor'); back.append(backLabel);
    back.title = t('Return to editor (Tab)'); back.setAttribute('aria-label', t('Return to editor'));
    map.title = t('Map only (Tab)'); map.setAttribute('aria-label', t('Map only')); map.setAttribute('aria-pressed', 'false');
    query('.map-builder__history-tools').before(library, map);
    query('.map-builder__canvas-wrap').append(back);
    const libraryClosed = () => root.classList.contains('is-library-collapsed');
    const showLibrary = open => { if (libraryClosed() === open) libraryToggle.click(); };
    const refresh = () => {
        const open = !libraryClosed();
        const label = t(open ? 'Hide asset library' : 'Show asset library');
        library.title = label; library.setAttribute('aria-label', label);
        library.setAttribute('aria-expanded', String(open));
        libraryToggle.title = label; libraryToggle.setAttribute('aria-label', label);
        back.hidden = !snapshot;
    };
    const originalLibraryTitle = libraryToggle.getAttribute('title');
    const originalLibraryLabel = libraryToggle.getAttribute('aria-label');
    const restore = () => {
        if (!snapshot) return;
        tools.onLayoutChange();
        const previous = snapshot; snapshot = null;
        root.classList.remove('is-map-only');
        tools.setOpen(previous.tools);
        showLibrary(previous.library);
        map.setAttribute('aria-pressed', 'false');
        refresh(); viewport.focus({ preventScroll: true });
    };
    const toggleMap = () => {
        if (snapshot) { restore(); return; }
        tools.onLayoutChange();
        snapshot = { tools: tools.isOpen(), library: !libraryClosed() };
        viewport.focus({ preventScroll: true });
        root.classList.add('is-map-only'); map.setAttribute('aria-pressed', 'true'); refresh();
    };
    library.addEventListener('click', () => { libraryToggle.click(); refresh(); }, { signal });
    // Capture runs before the workspace's existing library-state click handler.
    libraryToggle.addEventListener('click', tools.onLayoutChange, { signal, capture: true });
    libraryToggle.addEventListener('click', () => {
        refresh();
        if (libraryClosed()) library.focus({ preventScroll: true });
    }, { signal });
    map.addEventListener('click', toggleMap, { signal });
    back.addEventListener('click', restore, { signal });
    // Tab keeps its normal navigation role in controls and native modals.
    root.addEventListener('keydown', event => {
        if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
        if (event.key === 'Escape' && snapshot) {
            event.preventDefault(); event.stopImmediatePropagation(); restore(); return;
        }
        if (event.key !== 'Tab' || event.shiftKey || event.target.closest(
            'input,select,textarea,button,a,summary,[contenteditable],[role=tab],[role=dialog],[role=menu]')) return;
        event.preventDefault(); event.stopImmediatePropagation(); toggleMap();
    }, { signal, capture: true });
    const observer = new MutationObserver(refresh);
    observer.observe(root, { attributes: true, attributeFilter: ['class'] });
    refresh();
    return { restore, refresh, dispose() {
        restore(); observer.disconnect();
        for (const node of generated) node.remove();
        for (const [name, value] of [['title', originalLibraryTitle], ['aria-label', originalLibraryLabel]]) {
            if (value === null) libraryToggle.removeAttribute(name); else libraryToggle.setAttribute(name, value);
        }
    } };
}
