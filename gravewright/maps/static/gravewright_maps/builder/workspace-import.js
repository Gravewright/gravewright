/** Asset import/edit modals; workspace persistence owns permanent removal. */
import { createDoorArtworkPreview } from './door-artwork-preview.js';
import { bundledAssetPacks, bundledAssetUrl, bundledAssetFile } from './bundled-assets.js';

const searchText = value => String(value || '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
/** Search authored image names and pack metadata while retaining each image's type. */
export function matchingIncludedAssets(pack, { query = '', role = '' } = {}) {
    const words = searchText(query).trim().split(/\s+/).filter(Boolean);
    return pack.assets.filter(asset => (!role || (asset.role || pack.role) === role)
        && words.every(word => searchText([pack.name, pack.collection, pack.author, asset.name].join(' ')).includes(word)));
}
/** Resolve per-image roles and session receipts against the current project. */
export function includedPackPlan(pack, installed, projectAssets) {
    const present = new Set(projectAssets.map(entry => entry.assetId));
    return pack.assets.map(asset => {
        const id = installed.get(asset.file);
        return { asset, role: asset.role || pack.role, id, inProject: Boolean(id && present.has(id)) };
    });
}

export function createWorkspaceImport({ root, state, t, locale, signal, isBusy, isDisposed,
    beforeOpen, modals, setBusy, api, refreshLibrary, removeAsset, renderLayers, openMapImport, library, commit }) {
    const $ = selector => root.querySelector(selector);
    const { assetInfo, assetName, assetUsedByOtherRole, classify, familyGroups, roleFor } = library;
    const installedImages = new Map(), observedImages = new Set();
    function openImport(asset = null) {
        if (isBusy() || state.preview || isDisposed()) return;
        beforeOpen();
        if (modals.current) return;
        const modal = $('[data-builder-import-template]').content.firstElementChild.cloneNode(true);
        const modalForm = modal.querySelector('form'), roleInput = modal.querySelector('[data-builder-import-role]');
        const familyInput = modal.querySelector('[data-builder-import-family]'), filesInput = modal.querySelector('[data-builder-upload]');
        const collectionInput = modal.querySelector('[data-builder-import-collection]'), collections = modal.querySelector('[data-builder-import-collections]');
        const nameInput = modal.querySelector('[data-builder-import-name-input]'), list = modal.querySelector('datalist');
        const sizeInput = modal.querySelector('[data-builder-import-size]');
        sizeInput.value = assetInfo(asset?.id)?.defaultSize ?? '';
        const remove = modal.querySelector('[data-builder-asset-remove]');
        const alert = modal.querySelector('[role=alert]'), local = new AbortController();
        let working = false, removeModal;
        const completed = new Map();
        const readyMap = modal.querySelector('[data-builder-ready-map]');
        readyMap.hidden = Boolean(asset);
        readyMap.addEventListener('click', () => { modal.close(); openMapImport(); }, { signal: local.signal });
        list.id = 'builder-families-' + crypto.randomUUID(); familyInput.setAttribute('list', list.id);
        collections.id = 'builder-collections-' + crypto.randomUUID(); collectionInput.setAttribute('list', collections.id);
        collections.replaceChildren(...[...new Set(state.document.assets.map(entry => entry.collection).filter(Boolean))]
            .sort((a, b) => a.localeCompare(b, locale())).map(name => new Option(name, name)));
        roleInput.value = asset ? roleFor(asset.id) || state.role : state.role;
        const doorArtwork = createDoorArtworkPreview(t);
        roleInput.closest('label').after(doorArtwork.element);
        let previewUrl;
        function previewDoor() {
            if (previewUrl) URL.revokeObjectURL(previewUrl);
            previewUrl = null;
            doorArtwork.element.hidden = roleInput.value !== 'door';
            if (doorArtwork.element.hidden) { doorArtwork.update(null); return; }
            const file = filesInput.files[0];
            if (!asset && file && file.size <= 25 * 1024 * 1024 && /^image\/(png|jpeg|webp)$/.test(file.type)) {
                previewUrl = URL.createObjectURL(file);
            }
            doorArtwork.update(asset || (previewUrl ? { url: previewUrl } : null));
        }
        const sizeVisibility = () => { sizeInput.closest('label').hidden = !['floor', 'decoration'].includes(roleInput.value); };
        sizeVisibility(); roleInput.addEventListener('change', sizeVisibility, { signal: local.signal });
        previewDoor();
        roleInput.addEventListener('change', previewDoor, { signal: local.signal });
        filesInput.addEventListener('change', previewDoor, { signal: local.signal });
        modal.addEventListener('close', () => { if (previewUrl) URL.revokeObjectURL(previewUrl); }, { once: true });
        if (asset) {
            remove.hidden = false;
            modal.removeAttribute('data-builder-import-modal'); modal.dataset.builderAssetModal = '';
            modal.querySelector('strong').textContent = t('Edit asset');
            modal.querySelector('[data-builder-import-submit]').textContent = t('Save');
            modal.querySelector('[data-builder-import-files]').hidden = true; filesInput.required = false;
            modal.querySelector('[data-builder-import-name]').hidden = false; nameInput.required = true;
            nameInput.value = assetName(asset); familyInput.value = assetInfo(asset.id)?.family || '';
            collectionInput.value = assetInfo(asset.id)?.collection || '';
        }
        function families() {
            list.replaceChildren(...familyGroups(roleInput.value).map(entry => new Option(entry.name, entry.name)));
            familyInput.setCustomValidity('');
        }
        function close() { if (!working) modal.close(); }
        families();
        roleInput.addEventListener('change', families, { signal: local.signal });
        familyInput.addEventListener('input', () => familyInput.setCustomValidity(''), { signal: local.signal });
        filesInput.addEventListener('change', () => completed.clear(), { signal: local.signal });
        modal.querySelector('[data-builder-import-cancel]').addEventListener('click', close, { signal: local.signal });
        modal.querySelector('[data-builder-import-close]').addEventListener('click', close, { signal: local.signal });
        modal.addEventListener('close', () => { removeModal?.close(true); local.abort(); if (modals.current === modal) modals.current = null; }, { once: true });
        signal.addEventListener('abort', () => modal.close(true), { once: true, signal: local.signal });
        remove.addEventListener('click', () => {
            if (!asset || working || isBusy() || isDisposed() || removeModal) return;
            const confirmation = $('[data-builder-asset-remove-template]').content.firstElementChild.cloneNode(true);
            const issue = confirmation.querySelector('[role=alert]');
            confirmation.querySelector('[data-builder-asset-remove-message]').textContent = t(
                'Remove “{name}” from this campaign? This also removes it from other projects and scenes that use it.', { name: assetName(asset) });
            for (const selector of ['[data-builder-asset-remove-cancel]', '[data-builder-asset-remove-close]']) {
                confirmation.querySelector(selector).addEventListener('click', () => { if (!working) confirmation.close(); }, { signal: local.signal });
            }
            confirmation.addEventListener('close', () => { removeModal = null; }, { once: true });
            confirmation.querySelector('[data-builder-asset-remove-submit]').addEventListener('click', async () => {
                if (working || isBusy() || isDisposed()) return;
                working = true; issue.hidden = true; setBusy(true);
                for (const control of [...modal.querySelectorAll('button,input,select'), ...confirmation.querySelectorAll('button')]) control.disabled = true;
                let removed = false;
                try {
                    await removeAsset(asset);
                    removed = true;
                } catch (cause) {
                    if (cause.name !== 'AbortError' && !isDisposed()) { issue.textContent = cause.message; issue.hidden = false; }
                } finally {
                    working = false;
                    if (!isDisposed()) {
                        setBusy(false);
                        for (const control of [...modal.querySelectorAll('button,input,select'), ...confirmation.querySelectorAll('button')]) control.disabled = false;
                    }
                }
                if (!isDisposed()) {
                    if (removed) { confirmation.close(); modal.close(); $('[data-builder-import]').focus({ preventScroll: true }); }
                    else confirmation.querySelector('[data-builder-asset-remove-submit]').focus({ preventScroll: true });
                }
            }, { signal: local.signal });
            removeModal = modals.mount(confirmation, { nested: true, canClose: () => !working });
            confirmation.querySelector('form').addEventListener('submit', event => event.preventDefault(), { signal: local.signal });
        }, { signal: local.signal });
        modalForm.addEventListener('submit', async event => {
            event.preventDefault();
            if (working || isBusy() || !modalForm.reportValidity()) return;
            const role = roleInput.value, family = familyInput.value.trim(), files = [...filesInput.files];
            const collection = collectionInput.value.trim();
            const conflict = state.document.assets.some(entry => entry.family === family && family && entry.role !== role
                && (!asset || entry.assetId !== asset.id));
            if (conflict) {
                alert.textContent = t('An asset family must contain only one asset type.'); alert.hidden = false;
                familyInput.setCustomValidity(t('An asset family must contain only one asset type.'));
                familyInput.reportValidity(); return;
            }
            if (family.length > 80 || family.includes('\0') || collection.length > 80 || collection.includes('\0')) {
                alert.textContent = t('Invalid map asset metadata.'); alert.hidden = false; return;
            }
            if (asset && assetUsedByOtherRole(asset.id, role)) {
                alert.textContent = t('This asset is already used by another brush. Upload a separate copy to use a different type.'); alert.hidden = false; return;
            }
            if (!asset && files.some(file => file.size > 25 * 1024 * 1024)) {
                alert.textContent = t('Choose an image up to 25 MB.'); alert.hidden = false; return;
            }
            if (!asset && state.document.assets.length + files.length - completed.size > (state.limits.maxAssets || 256)) {
                alert.textContent = t('The map has too many assets.'); alert.hidden = false; return;
            }
            working = true; alert.hidden = true; setBusy(true);
            for (const control of modal.querySelectorAll('button,input,select')) control.disabled = true;
            let imported;
            function metadata(id) {
                classify(id, role, family);
                const entry = assetInfo(id);
                if (family) entry.family = family; else delete entry.family;
                if (collection) entry.collection = collection; else delete entry.collection;
                if (!sizeInput.closest('label').hidden && sizeInput.value !== '') entry.defaultSize = Number(sizeInput.value); else delete entry.defaultSize;
                if (asset) entry.name = nameInput.value.trim();
                commit();
            }
            try {
                if (asset) { metadata(asset.id); imported = asset.id; }
                else {
                    for (const [index, file] of files.entries()) {
                        let id = completed.get(index);
                        if (!id) {
                            const body = new FormData();
                            body.append('file', file);
                            id = (await api(`/api/containers/${root.dataset.campaignId}/library/upload`, body)).id;
                            completed.set(index, id);
                        }
                        metadata(id); imported = id;
                    }
                    await refreshLibrary();
                }
            } catch (cause) {
                if (cause.name !== 'AbortError' && !isDisposed()) {
                    let message = t(cause.message);
                    if (completed.size) {
                        message += '\n' + t('Import interrupted. Imported images: {count}. Retry to continue from the remaining images.', { count: completed.size });
                        try { await refreshLibrary(); }
                        catch (refreshError) { message += '\n' + refreshError.message; }
                    }
                    alert.textContent = message; alert.hidden = false;
                }
                imported = null;
            } finally {
                working = false;
                if (!isDisposed()) {
                    setBusy(false);
                    for (const control of modal.querySelectorAll('button,input,select')) control.disabled = false;
                }
            }
            if (imported && !isDisposed()) {
                // Open the imported type's category so its new card is in view.
                state.libraryRole = role; state.libraryFilter = role; state.libraryOpen = true;
                if (family) library.chooseFamily(family, role); else library.chooseBrushAsset(imported, role);
                library.renderAssets(); renderLayers(); modal.close();
            }
        }, { signal: local.signal });
        modals.current = modals.mount(modal, { canClose: () => !working });
    }
    function openIncludedPacks() {
        if (isBusy() || state.preview || isDisposed() || modals.current) return;
        beforeOpen();
        const modal = $('[data-builder-included-template]').content.firstElementChild.cloneNode(true);
        const form = modal.querySelector('form'), select = modal.querySelector('[data-builder-included-select]');
        const alert = modal.querySelector('[role=alert]'), status = modal.querySelector('[role=status]');
        const submit = modal.querySelector('[data-builder-included-submit]');
        const preview = modal.querySelector('[data-builder-included-preview]');
        const credit = modal.querySelector('[data-builder-included-credit]');
        const source = modal.querySelector('[data-builder-included-source]');
        const search = modal.querySelector('[data-builder-included-search]');
        const collection = modal.querySelector('[data-builder-included-collection]');
        const type = modal.querySelector('[data-builder-included-type]');
        const count = modal.querySelector('[data-builder-included-count]');
        const more = modal.querySelector('[data-builder-included-more]');
        const detail = modal.querySelector('[data-builder-included-detail]');
        const progress = modal.querySelector('[data-builder-included-progress]');
        const viewLibrary = modal.querySelector('[data-builder-included-library]');
        const local = new AbortController(), listen = { signal: local.signal };
        let working = false, needsRefresh = false, shown = 24;
        const roleLabel = role => t({ floor: 'Floor', wall: 'Wall', door: 'Door', decoration: 'Objects' }[role] || 'Mixed assets');
        collection.replaceChildren(new Option(t('All collections'), ''), ...[...new Set(bundledAssetPacks.map(pack => pack.collection))]
            .sort((a, b) => a.localeCompare(b, locale())).map(name => new Option(name, name)));
        type.replaceChildren(new Option(t('All asset types'), ''), ...['floor', 'wall', 'door', 'decoration']
            .map(role => new Option(roleLabel(role), role)));
        modal.querySelector('[data-builder-included-credits]').href = new URL('./bundled-assets/CREDITS.html', import.meta.url).href;
        function pack() { return bundledAssetPacks.find(pack => pack.id === select.value); }
        function plan() {
            // An image removed from both the project and library can be installed again.
            for (const [file, id] of installedImages) {
                if (state.assets.some(asset => asset.id === id)) observedImages.add(id);
                else if (observedImages.has(id) && !assetInfo(id)) installedImages.delete(file);
            }
            return pack() ? includedPackPlan(pack(), installedImages, state.document.assets) : [];
        }
        function matches(chosen) { return matchingIncludedAssets(chosen, { query: search.value, role: type.value }); }
        function gallery() {
            const chosen = pack(), entries = chosen ? matches(chosen) : [];
            preview.replaceChildren(); detail.hidden = true;
            count.textContent = t('Showing {shown} of {total} matching images.', { shown: Math.min(shown, entries.length), total: entries.length });
            for (const entry of entries.slice(0, shown)) {
                const button = document.createElement('button'); button.type = 'button';
                button.dataset.builderIncludedImage = entry.file;
                button.setAttribute('aria-label', t('Inspect image: {name}', { name: entry.name }));
                const image = document.createElement('img'); image.src = bundledAssetUrl(entry);
                image.alt = ''; image.width = 128; image.height = 112; image.loading = 'lazy';
                const name = document.createElement('span'); name.textContent = entry.name; name.translate = false;
                const role = document.createElement('small'); role.textContent = roleLabel(entry.role || chosen.role);
                button.append(image, name, role);
                button.onclick = () => {
                    detail.querySelector('img').src = bundledAssetUrl(entry);
                    detail.querySelector('img').alt = entry.name;
                    detail.querySelector('figcaption').textContent = entry.name + ' · ' + roleLabel(entry.role || chosen.role);
                    detail.hidden = false; detail.scrollIntoView({ block: 'nearest' });
                };
                preview.append(button);
            }
            more.hidden = entries.length <= shown;
        }
        function filterPacks() {
            const previous = select.value;
            const packs = bundledAssetPacks.filter(pack => (!collection.value || pack.collection === collection.value) && matches(pack).length);
            select.replaceChildren(...packs.map(pack => new Option(pack.name + ' · ' + roleLabel(pack.role)
                + ' · ' + matches(pack).length, pack.id)));
            if (packs.some(pack => pack.id === previous)) select.value = previous;
            select.disabled = !packs.length;
            showSelection();
        }
        function showSelection() {
            const chosen = pack(), remaining = plan().filter(entry => !entry.inProject);
            alert.hidden = true; shown = 24; progress.hidden = true;
            modal.querySelector('[data-builder-included-pack]').hidden = !chosen;
            submit.textContent = t('Install selected pack');
            viewLibrary.hidden = true;
            if (!chosen) {
                status.textContent = t('No matching images. Try another search or clear the filters.');
                submit.disabled = true; gallery(); return;
            }
            credit.textContent = t('{count} images · {license} · by {author}', {
                count: chosen.assets.length, license: chosen.license, author: chosen.author });
            source.href = chosen.source;
            gallery();
            status.textContent = remaining.length ? t('{count} images to install in this project.', { count: remaining.length })
                : t('This pack is already installed in this project.');
            submit.disabled = !remaining.length && !needsRefresh;
            viewLibrary.hidden = remaining.length > 0;
        }
        function fail(message) {
            alert.textContent = message; alert.hidden = false;
            alert.scrollIntoView({ block: 'nearest' }); alert.focus({ preventScroll: true });
        }
        select.addEventListener('change', showSelection, listen);
        search.addEventListener('input', filterPacks, listen);
        collection.addEventListener('change', filterPacks, listen);
        type.addEventListener('change', filterPacks, listen);
        more.addEventListener('click', () => { shown += 24; gallery(); }, listen);
        modal.querySelector('[data-builder-included-hide-preview]').addEventListener('click', () => {
            detail.hidden = true; preview.querySelector('button')?.focus({ preventScroll: true });
        }, listen);
        modal.querySelector('[data-builder-included-clear]').addEventListener('click', () => {
            search.value = ''; collection.value = ''; type.value = ''; filterPacks(); search.focus();
        }, listen);
        viewLibrary.addEventListener('click', () => {
            const chosen = pack(); if (!chosen || working) return;
            const role = type.value || chosen.assets[0]?.role || chosen.role;
            state.libraryRole = role; state.libraryFilter = role; state.libraryCollection = chosen.collection;
            state.libraryOpen = true; $('[data-builder-search]').value = ''; library.renderAssets(); modal.close();
        }, listen);
        for (const control of modal.querySelectorAll('[data-builder-included-close], [data-builder-included-cancel]')) {
            control.addEventListener('click', () => { if (!working) modal.close(); }, listen);
        }
        modal.addEventListener('close', () => { local.abort(); if (modals.current === modal) modals.current = null; }, { once: true });
        signal.addEventListener('abort', () => modal.close(true), { once: true, signal: local.signal });
        form.addEventListener('submit', async event => {
            event.preventDefault();
            if (working || isBusy() || !pack()) return;
            const selected = pack(), entries = plan().filter(entry => !entry.inProject);
            if (!entries.length && !needsRefresh) return;
            const available = Math.max(0, (state.limits.maxAssets || 256) - state.document.assets.length);
            if (entries.length > available) {
                fail(t('This pack needs {count} asset slots; this project has {available} available. Choose a smaller pack or remove unused assets.',
                    { count: entries.length, available }));
                return;
            }
            working = true; alert.hidden = true; setBusy(true); form.setAttribute('aria-busy', 'true');
            progress.hidden = false; progress.max = entries.length || 1; progress.value = 0;
            submit.textContent = t('Installing…'); viewLibrary.hidden = true;
            for (const control of modal.querySelectorAll('button,select,input')) control.disabled = true;
            let completed = 0, imported = null;
            try {
                for (const entry of entries) {
                    status.textContent = t('Installing images: {count} of {total}.', { count: completed, total: entries.length });
                    let id = entry.id;
                    if (!id) {
                        const body = new FormData(); body.append('file', await bundledAssetFile(entry.asset, local.signal));
                        id = (await api(`/api/containers/${root.dataset.campaignId}/library/upload`, body)).id;
                        installedImages.set(entry.asset.file, id);
                    }
                    classify(id, entry.role);
                    const metadata = assetInfo(id); metadata.collection = selected.collection;
                    metadata.name = entry.asset.name;
                    commit(); completed += 1; imported = { id, role: entry.role };
                    progress.value = completed;
                    status.textContent = t('Installing images: {count} of {total}.', { count: completed, total: entries.length });
                }
                needsRefresh = true;
                await refreshLibrary(); needsRefresh = false;
                status.textContent = t('Installed {count} images in this project.', { count: selected.assets.length });
            } catch (cause) {
                if (cause.name !== 'AbortError' && !isDisposed()) {
                    let message = cause instanceof TypeError ? t('Could not reach the server. Check your connection and try again.') : t(cause.message);
                    message += '\n' + t('Import interrupted. Imported images: {count}. Retry to continue from the remaining images.', { count: completed });
                    try { await refreshLibrary(); needsRefresh = false; } catch (refreshError) { needsRefresh = true; message += '\n' + refreshError.message; }
                    fail(message);
                }
                imported = null;
                status.textContent = t('Installation interrupted. Your installed images are kept.');
            } finally {
                working = false;
                if (!isDisposed()) {
                    setBusy(false); form.setAttribute('aria-busy', 'false');
                    for (const control of modal.querySelectorAll('button,select,input')) control.disabled = false;
                    submit.disabled = !plan().some(entry => !entry.inProject) && !needsRefresh;
                    submit.textContent = t(imported ? 'Install selected pack' : 'Retry installation');
                    viewLibrary.hidden = !submit.disabled;
                    library.renderAssets(); renderLayers();
                }
            }
            if (imported && !isDisposed()) {
                state.libraryRole = imported.role; state.libraryFilter = imported.role;
                state.libraryCollection = selected.collection; state.libraryOpen = true;
                library.chooseBrushAsset(imported.id, imported.role); library.renderAssets();
            }
        }, listen);
        filterPacks();
        modals.current = modals.mount(modal, { canClose: () => !working });
        search.focus({ preventScroll: true });
    }
    return { openImport, openIncludedPacks };
}
