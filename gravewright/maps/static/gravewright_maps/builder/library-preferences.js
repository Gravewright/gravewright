/** Personal library browsing state, isolated by account and campaign. */
export function libraryStorageKey(profile, campaign) {
    return `gravewright.builder.library.${encodeURIComponent(profile || '')}.${encodeURIComponent(campaign || '')}`;
}
const ids = values => [...new Set(Array.isArray(values) ? values.filter(value => typeof value === 'string' && /^[\da-f-]{36}$/i.test(value)) : [])];
export function normalizeLibraryPreferences(value) {
    return {
        favorites: ids(value?.favorites).slice(0, 4096), recent: ids(value?.recent).slice(0, 60),
        view: ['all', 'favorites', 'recent'].includes(value?.view) ? value.view : 'all',
        thumbnail: ['small', 'medium', 'large'].includes(value?.thumbnail) ? value.thumbnail : 'medium',
        collection: typeof value?.collection === 'string' && value.collection.length <= 80 ? value.collection : '',
    };
}
export function recordRecent(preferences, used) {
    return normalizeLibraryPreferences({ ...preferences, recent: [...ids(Array.isArray(used) ? [...used].reverse() : []), ...preferences.recent] });
}
/** Longest side in cells, retaining image proportions and valid minimum dimensions. */
export function assetDimensions(asset, size) {
    if (![asset?.width, asset?.height, size].every(Number.isFinite) || asset.width <= 0 || asset.height <= 0 || size < .05 || size > 100) return null;
    const ratio = Math.max(.0005, Math.min(2000, asset.width / asset.height));
    const width = ratio >= 1 ? size : size * ratio, height = ratio >= 1 ? size / ratio : size;
    const factor = Math.max(1, .05 / Math.min(width, height));
    return { width: Math.min(100, width * factor), height: Math.min(100, height * factor) };
}
