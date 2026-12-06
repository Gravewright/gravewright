/** Map Builder size, count and work limits shared by the editor modules.
 *
 * The defaults match the server's smallest configuration. The server sends the
 * installation's values (Settings → Map Builder) with the project list, and the
 * workspace applies them here before anything is edited.
 */
const defaults = Object.freeze({
    maxColumns: 200, maxRows: 200, maxPixels: 16_777_216, maxObjects: 2000, maxAssets: 256, maxLayers: 32,
    maxFloorDocumentPoints: 16_384, maxFloorShapeWork: 8_388_608, maxPaintPixels: 67_108_864,
    maxTerrainDocumentDabs: 8192, maxTerrainBrushPixels: 67_108_864, maxDocumentBytes: 1_000_000,
});

export const builderLimits = { ...defaults };

/** Replace the limits with the server's; missing or invalid values keep the defaults. */
export function applyBuilderLimits(server = {}) {
    for (const key of Object.keys(defaults)) {
        const value = server?.[key];
        builderLimits[key] = Number.isSafeInteger(value) && value > 0 ? value : defaults[key];
    }
    return builderLimits;
}
