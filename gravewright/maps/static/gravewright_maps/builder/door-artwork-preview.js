/** Explain and preview the native door's length/thickness image mapping. */
export function createDoorArtworkPreview(t) {
    const element = document.createElement('section');
    element.className = 'map-builder__door-artwork';
    element.dataset.builderDoorArtwork = '';
    element.dataset.builderPropertySection = 'appearance';
    const guidance = document.createElement('p');
    guidance.textContent = t('Use a horizontal door image viewed from above, from hinge to latch. A front view will be flattened.');
    const dimensions = document.createElement('p');
    const originalLabel = document.createElement('span');
    originalLabel.textContent = t('Original image');
    const original = document.createElement('img');
    original.className = 'map-builder__door-artwork-original';
    original.alt = t('Original image');
    const fittedLabel = document.createElement('span');
    fittedLabel.textContent = t('Fitted to the door');
    const frame = document.createElement('div');
    frame.className = 'map-builder__door-artwork-frame';
    const fitted = document.createElement('img');
    fitted.alt = t('Fitted to the door');
    frame.append(fitted);
    element.append(guidance, dimensions, originalLabel, original, fittedLabel, frame);
    function update(asset, door) {
        const ratio = door ? Math.hypot(door.x2 - door.x1, door.y2 - door.y1) / door.thickness : 5;
        dimensions.textContent = door
            ? t('Opening ÷ thickness: {ratio}:1. Match this image proportion.', { ratio: Number(ratio.toFixed(2)) })
            : t('Example below: 1-cell opening × 0.2-cell thickness (5:1). The final shape depends on the door you draw.');
        // Bound the preview's height for unusually thick, short doors; retain
        // the exact ratio instead of stretching the example a second time.
        fitted.style.width = `min(100%, ${160 * ratio}px)`;
        fitted.style.aspectRatio = String(ratio);
        for (const node of [originalLabel, original, fittedLabel, frame]) node.hidden = !asset?.url;
        for (const image of [original, fitted]) {
            if (asset?.url) image.src = asset.url;
            else image.removeAttribute('src');
        }
    }
    update(null, null);
    return { element, update };
}
