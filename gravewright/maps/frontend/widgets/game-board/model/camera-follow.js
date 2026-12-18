/** Reserve edge-mounted table chrome without following arbitrary floating windows. */
export function cameraArea(surface, obstacles = []) {
    const area = {left: 0, top: 0, right: surface.width, bottom: surface.height};
    for (const rect of obstacles) {
        if (rect.right <= 0 || rect.bottom <= 0 || rect.left >= surface.width || rect.top >= surface.height) continue;
        const width = rect.right - rect.left, height = rect.bottom - rect.top;
        if (width <= 0 || height <= 0) continue;
        if (height > width) {
            if (rect.left <= 1) area.left = Math.max(area.left, rect.right);
            if (rect.right >= surface.width - 1) area.right = Math.min(area.right, rect.left);
        } else {
            if (rect.top <= 1) area.top = Math.max(area.top, rect.bottom);
            // The bottom dock floats slightly above the edge.
            if (rect.bottom >= surface.height - 24) area.bottom = Math.min(area.bottom, rect.top);
        }
    }
    return area;
}

/** Minimal translation at the safe boundary; zoom and the other axis stay untouched. */
export function followViewport(view, point, area) {
    if (![view.x, view.y, view.scale, point.x, point.y].every(Number.isFinite) || view.scale <= 0) return;
    const width = area.right - area.left, height = area.bottom - area.top;
    if (width <= 0 || height <= 0) return;
    const padX = Math.min(width / 2, Math.min(48, width / 4) + (point.halfWidth || 0) * view.scale);
    const padY = Math.min(height / 2, Math.min(48, height / 4) + (point.halfHeight || 0) * view.scale);
    const x = view.x + point.x * view.scale, y = view.y + point.y * view.scale;
    const dx = Math.max(area.left + padX, Math.min(area.right - padX, x)) - x;
    const dy = Math.max(area.top + padY, Math.min(area.bottom - padY, y)) - y;
    if (Math.abs(dx) + Math.abs(dy) < .01) return;
    return {x: view.x + dx, y: view.y + dy, scale: view.scale};
}
