/** Campaign assets, brush choices and their library/material controls. */
import { libraryStorageKey, normalizeLibraryPreferences, recordRecent, assetDimensions } from './library-preferences.js';
import { createLibraryPreview } from './library-preview.js';
import { familyAssetIds, objectKinds } from './model.js';
import { isNativeKind, renderNativeLibrary } from './native-controls.js';

export function libraryAssetMatches(asset, metadata, query) {
    const normalize = value => String(value || '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
    const text = normalize([metadata?.name || asset.name, metadata?.family, metadata?.collection].join(' '));
    return normalize(query).trim().split(/\s+/).filter(Boolean).every(word => text.includes(word));
}

export function createWorkspaceLibrary({ root, state, t, locale, signal, isBusy, commit,
    onBrushChosen, renderDockTools, chooseNativePreset, applyPreviewControls,
    onMaterialChosen, openImport, notify, selected }) {
    const $ = selector => root.querySelector(selector);
    const kindForTool = tool => tool === 'decoration' ? 'decorations' : tool + 's';
    const roleForKind = kind => kind === 'decorations' ? 'decoration' : kind.slice(0, -1);
    const isSmartDecoration = item => Boolean(item?.lever || item?.torch);
    const storageKey = libraryStorageKey(root.dataset.profileId, root.dataset.campaignId);
    let preferences = normalizeLibraryPreferences(), storageWarning = false, familyBrushSize;
    try { preferences = normalizeLibraryPreferences(JSON.parse(localStorage.getItem(storageKey))); } catch { /* Browsing remains usable without storage. */ }
    if (!state.libraryCollection) state.libraryCollection = preferences.collection;
    const preview = createLibraryPreview(root, { signal, assetById, assetName });
    function savePreferences() {
        preferences.collection = state.libraryCollection;
        try { localStorage.setItem(storageKey, JSON.stringify(preferences)); }
        catch {
            if (!storageWarning) { storageWarning = true; notify(t('Could not save library preferences in this browser.'), [], 'error'); }
        }
    }
    function recordUsage(refs) {
        const used = refs.map(ref => state.document[ref.kind]?.find(item => item.id === ref.id)?.assetId).filter(Boolean);
        if (!used.length) return;
        preferences = recordRecent(preferences, used); savePreferences();
        if (preferences.view === 'recent') renderAssets();
    }
    $('[data-builder-library-view]').value = preferences.view;
    $('[data-builder-thumbnail-size]').value = preferences.thumbnail;
    $('[data-builder-library-view]').addEventListener('change', event => {
        if (isBusy() || state.preview) return;
        preferences.view = event.target.value; savePreferences(); renderAssets();
    }, { signal });
    function thumbnailSize() { root.dataset.thumbnailSize = preferences.thumbnail; }
    thumbnailSize();
    $('[data-builder-thumbnail-size]').addEventListener('change', event => {
        preferences.thumbnail = event.target.value; thumbnailSize(); savePreferences(); preview.hide();
    }, { signal });
    $('[data-builder-collection-filter]').addEventListener('change', () => {
        if (state.libraryFilter !== 'effect') {
            state.libraryCollection = $('[data-builder-collection-filter]').value; savePreferences();
        }
    }, { signal });

    function node(tag, attrs = {}, text) {
        const element = document.createElement(tag);
        for (const [key, value] of Object.entries(attrs)) {
            if (key === 'class') element.className = value;
            else element.setAttribute(key, value);
        }
        if (text !== undefined) element.textContent = text;
        return element;
    }
    function assetById(id) { return state.assets.find(value => value.id === id); }
    function roleFor(id) { return state.document.assets.find(value => value.assetId === id)?.role; }
    function assetInfo(id) { return state.document.assets.find(value => value.assetId === id); }
    function assetName(asset) { return assetInfo(asset.id)?.name || asset.name; }
    function assetUsedByOtherRole(id, role) {
        return objectKinds.some(kind => kind !== kindForTool(role) && (state.document[kind] || []).some(item =>
            item.assetId === id || Object.values(item.blueprint?.states || {}).some(state =>
                state.appearance === 'asset' && state.assetId === id) || Object.values(item.blueprint?.graphs || {}).some(graph =>
                graph.nodes.some(node => node.type === 'sprite' && node.appearance === 'asset' && node.assetId === id))));
    }
    function classificationError(id, role, family = assetInfo(id)?.family) {
        if (!assetInfo(id) && state.document.assets.length >= (state.limits.maxAssets || 256)) return 'The map has too many assets.';
        if (assetUsedByOtherRole(id, role)) return 'This asset is already used by another brush. Upload a separate copy to use a different type.';
        if (family && state.document.assets.some(entry => entry.assetId !== id && entry.family === family && entry.role !== role)) {
            return 'An asset family must contain only one asset type.';
        }
        return null;
    }
    function classify(id, role, family) {
        const error = classificationError(id, role, family);
        if (error) throw new Error(t(error));
        const existing = state.document.assets.find(value => value.assetId === id);
        if (existing) existing.role = role;
        else state.document.assets.push({ assetId: id, role });
    }
    function builtinAssetName(role) {
        return t(role === 'floor' ? 'Solid floor' : role === 'wall' ? 'Plain wall' : role === 'door' ? 'Native door' : 'Empty object');
    }
    function chooseBrushAsset(id, role = state.role, closePanel = false) {
        if (isBusy() || state.preview) return;
        try { if (id) classify(id, role); }
        catch (cause) { renderBrushMaterial(); notify(cause.message, [], 'error'); return; }
        state.selectedAssets[role] = id || null; state.selectedFamilies[role] = null;
        if (id) commit();
        onBrushChosen(role, closePanel);
    }
    function familyGroups(role) {
        const result = new Map();
        for (const entry of state.document.assets) {
            const asset = assetById(entry.assetId);
            if (!entry.family || !asset || role && entry.role !== role) continue;
            if (!result.has(entry.family)) result.set(entry.family, { name: entry.family, role: entry.role, assets: [] });
            result.get(entry.family).assets.push(asset);
        }
        return [...result.values()].sort((a, b) => a.name.localeCompare(b.name, locale()));
    }
    function brushAssetIds(role) {
        const family = state.selectedFamilies[role];
        const collection = state.selectedFamilyCollections?.[role];
        return family ? familyAssetIds(state.document, role, family).filter(id => assetById(id) && (!collection || assetInfo(id)?.collection === collection)) : [state.selectedAssets[role] || null];
    }
    function brushDimensions(id) {
        if (!state.selectedFamilies.decoration) return { width: state.brush.width, height: state.brush.height };
        const size = assetInfo(id)?.defaultSize;
        if (!Number.isFinite(size)) return { width: state.brush.width, height: state.brush.height };
        const first = brushAssetIds('decoration')[0];
        const initial = assetDimensions(assetById(first), assetInfo(first)?.defaultSize);
        const base = familyBrushSize || (initial && Math.max(initial.width, initial.height)) || Math.max(state.brush.width, state.brush.height);
        familyBrushSize = base;
        const factor = Math.max(state.brush.width, state.brush.height) / base;
        return assetDimensions(assetById(id), Math.min(100, Math.max(.05, size * factor))) || { width: state.brush.width, height: state.brush.height };
    }
    function chooseFamily(name, role = state.role, closePanel = false) {
        if (isBusy() || state.preview || !familyAssetIds(state.document, role, name).length) return;
        state.selectedFamilies[role] = name;
        const matchesCollection = familyAssetIds(state.document, role, name).some(id => assetInfo(id)?.collection === state.libraryCollection);
        (state.selectedFamilyCollections ||= {})[role] = matchesCollection ? state.libraryCollection : '';
        if (role === 'decoration') familyBrushSize = undefined;
        onBrushChosen(role, closePanel);
        if (role === 'decoration') familyBrushSize = Math.max(state.brush.width, state.brush.height);
    }
    function chooseMaterial(value, role = state.role) {
        if (value.startsWith('family:')) chooseFamily(value.slice(7), role);
        else chooseBrushAsset(value, role);
    }
    function renderBrushMaterial() {
        renderMaterialSelect($('[data-builder-brush-material]'), state.role, $('[data-builder-brush-thumbnail]'));
        for (const role of ['floor', 'wall']) renderMaterialSelect($(`[data-builder-room-material=${role}]`), role, $(`[data-builder-room-thumbnail=${role}]`));
    }
    function renderMaterialSelect(select, role, thumbnail) {
        if (!select) return;
        const family = state.selectedFamilies[role], active = state.selectedAssets[role];
        const assets = state.assets.filter(asset => roleFor(asset.id) === role)
            .sort((a, b) => assetName(a).localeCompare(assetName(b), locale()));
        const unclassified = state.assets.filter(asset => !roleFor(asset.id))
            .sort((a, b) => assetName(a).localeCompare(assetName(b), locale()));
        const families = familyGroups(role);
        select.replaceChildren(new Option(builtinAssetName(role), ''));
        if (families.length) {
            const group = node('optgroup', { label: t('Asset families') });
            for (const entry of families) group.append(new Option(entry.name, 'family:' + entry.name));
            select.append(group);
        }
        const images = node('optgroup', { label: t('Images') });
        for (const asset of assets) images.append(new Option(assetName(asset), asset.id));
        select.append(images);
        if (unclassified.length) {
            const group = node('optgroup', { label: t('Unclassified images') });
            for (const asset of unclassified) group.append(new Option(assetName(asset), asset.id));
            select.append(group);
        }
        select.value = family ? 'family:' + family : active || '';
        const asset = family ? assetById(brushAssetIds(role)[0]) : assetById(active);
        if (thumbnail) {
            thumbnail.hidden = !asset;
            if (asset) thumbnail.src = asset.url;
            else thumbnail.removeAttribute('src');
        }
    }
    function renderLibraryFilter() {
        const select = $('[data-builder-collection-filter]');
        if (!select) return null;
        const effects = state.libraryFilter === 'effect', label = effects ? 'Effect type' : 'Collection';
        select.setAttribute('aria-label', t(label));
        select.parentElement.querySelector('.map-builder__sr-only').textContent = t(label);
        if (effects) {
            select.replaceChildren(new Option(t('Particles'), 'particle'), new Option(t('Shaders'), 'shader'));
            select.value = state.effectLibraryTool;
        } else {
            const collections = [...new Set(state.document.assets.map(entry => entry.collection).filter(Boolean))]
                .sort((a, b) => a.localeCompare(b, locale()));
            select.replaceChildren(new Option(t('All collections'), ''), ...collections.map(name => new Option(name, name)));
            if (state.libraryCollection && !collections.includes(state.libraryCollection)) select.append(new Option(state.libraryCollection, state.libraryCollection));
            select.value = state.libraryCollection;
        }
        select.disabled = isBusy() || state.preview;
        return select;
    }
    function renderAssets() {
        preview.hide();
        const container = $('[data-builder-assets]'); container.replaceChildren();
        const light = ['light', 'effect'].includes(state.libraryFilter);
        $('[data-builder-library-view]').disabled = light || isBusy() || state.preview;
        $('[data-builder-thumbnail-size]').disabled = isBusy() || state.preview;
        root.dataset.libraryRole = state.libraryRole;
        container.hidden = false;
        container.classList.toggle('map-builder__asset-list--native', light);
        renderDockTools();
        const helper = $('[data-builder-library-help]');
        if (helper) { helper.hidden = !light; helper.textContent = light ? t('Choose a preset, then click the map to place it. Edit its settings in Selection.') : ''; }
        const search = $('[data-builder-search]').value.trim().toLocaleLowerCase(locale());
        const collection = renderLibraryFilter();
        if (light) {
            const count = renderNativeLibrary(container, { role: state.libraryFilter, effectTool: state.effectLibraryTool,
                search, choices: state.nativeChoices, t,
                choose: (tool, id) => chooseNativePreset(tool, id, true), signal });
            $('[data-builder-asset-count]').textContent = t('{count} matching presets', { count });
            $('[data-builder-assets-empty]').hidden = count > 0;
            $('[data-builder-assets-empty]').textContent = t('No matching presets.');
            $('[data-builder-classify]').hidden = true;
            renderBrushMaterial(); renderMaterials(); applyPreviewControls(); return;
        }
        const chosenCollection = state.libraryCollection;
        const assets = light ? [] : state.assets.filter(asset => (preferences.view === 'all' || preferences[preferences.view === 'favorites' ? 'favorites' : 'recent'].includes(asset.id)) && roleFor(asset.id) === state.libraryFilter
            && libraryAssetMatches(asset, assetInfo(asset.id), search)
            && (!collection?.value || assetInfo(asset.id)?.collection === collection.value));
        for (const role of ['floor', 'wall', 'door', 'decoration']) {
            const id = state.selectedAssets[role];
            if (id && (!assetById(id) || roleFor(id) !== role)) state.selectedAssets[role] = null;
        }
        for (const role of ['floor', 'wall', 'door', 'decoration']) {
            if (state.selectedFamilies[role] && !brushAssetIds(role).length) state.selectedFamilies[role] = null;
        }
        const active = state.selectedAssets[state.role];
        if (preferences.view === 'all' && state.libraryFilter === 'decoration' && !chosenCollection && t('Empty Object').toLocaleLowerCase(locale()).includes(search)) {
            const button = node('button', { type: 'button', class: 'map-builder__asset', 'data-builder-empty-object': '',
                'aria-pressed': String(state.tool === 'decoration' && !active && !state.selectedFamilies.decoration), title: t('Place an Empty Object') });
            const preview = node('span', { class: 'map-builder__empty-preview', 'aria-hidden': 'true' });
            preview.append($('[data-builder-empty-icon]').content.firstElementChild.cloneNode(true));
            button.append(preview, node('span', {}, t('Empty Object')));
            button.addEventListener('click', () => chooseBrushAsset(null, 'decoration', true), { signal }); container.append(button);
        }
        if (!light && preferences.view === 'all') for (const family of familyGroups()) {
            if (state.libraryFilter && family.role !== state.libraryFilter || !family.name.toLocaleLowerCase(locale()).includes(search)) continue;
            const members = family.assets.filter(asset => !chosenCollection || assetInfo(asset.id)?.collection === chosenCollection);
            if (!members.length) continue;
            const button = node('button', { type: 'button', class: 'map-builder__asset map-builder__family', 'data-family-name': family.name, 'data-family-role': family.role,
                title: t('Asset family: {name}', { name: family.name }), 'aria-pressed': String(state.selectedFamilies[state.role] === family.name && state.role === family.role) });
            const preview = node('span', { class: 'map-builder__family-preview', 'aria-hidden': 'true' });
            for (const asset of members.slice(0, 4)) preview.append(node('img', { src: asset.url, alt: '', loading: 'lazy', draggable: 'false' }));
            preview.append(node('span', { class: 'map-builder__family-count' }, String(members.length)));
            button.append(preview, node('span', { translate: 'no' }, family.name));
            button.addEventListener('click', () => chooseFamily(family.name, family.role, true), { signal }); container.append(button);
        }
        const roles = ['floor', 'wall', 'door', 'decoration'];
        const roleOrder = asset => { const index = roles.indexOf(roleFor(asset.id)); return index < 0 ? roles.length : index; };
        for (const asset of assets.sort((a, b) => preferences.view === 'recent' ? preferences.recent.indexOf(a.id) - preferences.recent.indexOf(b.id) : roleOrder(a) - roleOrder(b) || assetName(a).localeCompare(assetName(b), locale()))) {
            const role = roleFor(asset.id), aspect = asset.width / asset.height;
            const button = node('button', { type: 'button', class: 'map-builder__asset', 'aria-label': assetName(asset),
                'data-asset-id': asset.id, 'data-asset-role': role || '', 'aria-pressed': String(!state.selectedFamilies[state.role] && active === asset.id) });
            if (role === 'decoration' && Number.isFinite(aspect) && aspect > 1) button.style.setProperty('--builder-asset-aspect', String(Math.min(2, aspect)));
            const image = node('img', { src: asset.url, alt: '', loading: 'lazy', draggable: 'false' });
            button.append(image, node('span', { translate: 'no' }, assetName(asset)));
            button.addEventListener('click', () => chooseBrushAsset(asset.id, roleFor(asset.id) || state.role, true), { signal });
            button.addEventListener('dblclick', () => openImport(asset), { signal });
            button.addEventListener('contextmenu', event => { event.preventDefault(); openImport(asset); }, { signal });
            button.addEventListener('keydown', event => { if (event.key === 'ContextMenu' || event.shiftKey && event.key === 'F10') { event.preventDefault(); openImport(asset); } }, { signal });
            const card = node('div', { class: 'map-builder__asset-card' });
            const favorite = node('button', { type: 'button', class: 'map-builder__favorite', 'data-builder-favorite': asset.id,
                'aria-pressed': String(preferences.favorites.includes(asset.id)),
                'aria-label': t(preferences.favorites.includes(asset.id) ? 'Remove from favorites: {name}' : 'Add to favorites: {name}', { name: assetName(asset) }) }, '★');
            favorite.disabled = isBusy() || state.preview;
            favorite.addEventListener('click', () => {
                if (isBusy() || state.preview) return;
                preferences.favorites = preferences.favorites.includes(asset.id) ? preferences.favorites.filter(id => id !== asset.id) : [...preferences.favorites, asset.id];
                savePreferences(); renderAssets();
                const replacement = [...container.querySelectorAll('[data-builder-favorite]')].find(button => button.dataset.builderFavorite === asset.id);
                (replacement || $('[data-builder-library-view]')).focus({ preventScroll: true });
            }, { signal });
            card.append(button, favorite); container.append(card);
        }
        $('[data-builder-asset-count]').textContent = t('{count} matching images', { count: assets.length });
        $('[data-builder-assets-empty]').textContent = t(preferences.view === 'favorites' ? 'No favorite images in this selection.' : preferences.view === 'recent' ? 'No recently used images in this selection.' : state.assets.length ? 'No matching content.' : 'Upload your own textures and choose a brush to start.');
        $('[data-builder-assets-empty]').hidden = container.childElementCount > 0;
        $('[data-builder-classify]').hidden = light || !active;
        $('[data-builder-asset-role]').value = active ? roleFor(active) || state.role : state.role;
        if ($('[data-builder-asset-name]')) $('[data-builder-asset-name]').value = active ? assetName(assetById(active)) : '';
        if ($('[data-builder-asset-collection]')) $('[data-builder-asset-collection]').value = active ? assetInfo(active)?.collection || '' : '';
        renderBrushMaterial(); renderMaterials();
        applyPreviewControls();
    }
    function renderMaterials() {
        const container = $('[data-builder-material-list]');
        if (!container) return;
        container.replaceChildren();
        const item = selected(), kind = state.selection?.kind;
        const role = kind ? roleForKind(kind) : state.role;
        const current = item?.assetId || null;
        const title = $('[data-builder-material-name]');
        if (title) title.textContent = assetById(current) ? assetName(assetById(current)) : t('Default appearance');
        const choices = item?.empty || isNativeKind(kind) || state.selections.length > 1 ? [] : [null, ...state.assets.filter(asset => roleFor(asset.id) === role)];
        for (const asset of choices) {
            const button = node('button', { type: 'button', class: 'map-builder__material',
                'data-builder-material-id': asset?.id || '', 'aria-pressed': String(current === (asset?.id || null)),
                title: asset ? assetName(asset) : t('Default appearance'), 'aria-label': asset ? assetName(asset) : t('Default appearance') });
            if (asset) button.append(node('img', { src: asset.url, alt: '', loading: 'lazy', draggable: 'false' }));
            else button.append(node('span', { class: 'map-builder__material-default', 'aria-hidden': 'true' }));
            button.disabled = isBusy() || state.preview || !item || !asset && isSmartDecoration(item);
            button.addEventListener('click', () => onMaterialChosen(kind, asset?.id || null), { signal });
            container.append(button);
        }
    }
    return { recordUsage, brushDimensions, assetById, roleFor, assetInfo, assetName, assetUsedByOtherRole, classify,
        familyGroups, brushAssetIds, chooseBrushAsset, chooseFamily, chooseMaterial,
        renderBrushMaterial, renderAssets, renderMaterials };
}
