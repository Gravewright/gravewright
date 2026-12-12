/** Hover/focus enlargement without moving the gallery or opening a panel. */
export function createLibraryPreview(root, { signal, assetById, assetName }) {
    const gallery = root.querySelector('[data-builder-assets]');
    const preview = document.createElement('figure');
    preview.className = 'map-builder__asset-preview'; preview.dataset.builderAssetPreview = ''; preview.hidden = true;
    preview.id = 'builder-asset-preview-' + crypto.randomUUID();
    const image = document.createElement('img'), caption = document.createElement('figcaption');
    image.alt = ''; caption.translate = false; preview.append(image, caption); root.append(preview);
    let timer, dismiss, current;
    function hide() {
        clearTimeout(timer); clearTimeout(dismiss);
        current?.removeAttribute('aria-describedby'); current = null; preview.hidden = true; image.removeAttribute('src');
    }
    function show(button) {
        const asset = assetById(button?.dataset.assetId); if (!asset) return;
        hide(); current = button;
        timer = setTimeout(() => {
            if (!button.isConnected) return hide();
            image.src = asset.url; caption.textContent = assetName(asset); preview.hidden = false;
            button.setAttribute('aria-describedby', preview.id);
            const anchor = button.getBoundingClientRect(), box = preview.getBoundingClientRect();
            const left = anchor.left >= box.width + 16 ? anchor.left - box.width - 12 : Math.min(innerWidth - box.width - 8, anchor.right + 12);
            preview.style.left = Math.max(8, left) + 'px';
            preview.style.top = Math.max(8, Math.min(innerHeight - box.height - 8, anchor.top)) + 'px';
        }, 220);
    }
    function leave() { clearTimeout(timer); dismiss = setTimeout(hide, 140); }
    gallery.addEventListener('pointerover', event => {
        if (event.pointerType === 'touch') return;
        const button = event.target.closest('[data-asset-id]');
        if (button && !button.contains(event.relatedTarget)) show(button);
    }, { signal });
    gallery.addEventListener('pointerout', event => {
        const button = event.target.closest('[data-asset-id]');
        if (button && !button.contains(event.relatedTarget)) leave();
    }, { signal });
    gallery.addEventListener('focusin', event => {
        const button = event.target.closest('[data-asset-id]');
        if (button?.matches(':focus-visible')) show(button);
    }, { signal });
    gallery.addEventListener('focusout', hide, { signal });
    gallery.addEventListener('click', hide, { signal });
    preview.addEventListener('pointerenter', () => clearTimeout(dismiss), { signal });
    preview.addEventListener('pointerleave', leave, { signal });
    root.addEventListener('keydown', event => {
        if (event.key === 'Escape' && !preview.hidden) { event.preventDefault(); event.stopPropagation(); hide(); }
    }, { signal, capture: true });
    root.addEventListener('scroll', hide, { signal, capture: true });
    addEventListener('resize', hide, { signal });
    signal.addEventListener('abort', () => { hide(); preview.remove(); }, { once: true });
    return { hide };
}
