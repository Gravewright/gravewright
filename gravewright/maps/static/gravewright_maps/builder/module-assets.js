/** Install declared module image packs through the public campaign API. */
const roles = new Set(['floor', 'wall', 'door', 'decoration']);

/** Plan one atomic document change without replacing user classifications. */
export function moduleAssetPlan(projectAssets, response, maxAssets) {
    if (!Array.isArray(response?.assets) || !Array.isArray(response?.classifications)) {
        throw new Error('The module pack returned invalid asset metadata.');
    }
    const available = new Set(response.assets.map(asset => asset.id));
    const present = new Set(projectAssets.map(asset => asset.assetId));
    const families = new Map(projectAssets.filter(asset => asset.family).map(asset => [asset.family, asset.role]));
    const additions = [];
    for (const entry of response.classifications) {
        if (!available.has(entry.assetId) || !roles.has(entry.role)) {
            throw new Error('The module pack returned invalid asset metadata.');
        }
        if (present.has(entry.assetId)) continue;
        const metadata = { assetId: entry.assetId, role: entry.role };
        for (const key of ['name', 'collection']) if (entry[key]) metadata[key] = entry[key];
        if (entry.family && (!families.has(entry.family) || families.get(entry.family) === entry.role)) {
            metadata.family = entry.family; families.set(entry.family, entry.role);
        }
        additions.push(metadata); present.add(entry.assetId);
    }
    if (projectAssets.length + additions.length > maxAssets) throw new Error('The map has too many assets.');
    return additions;
}

export function createModuleAssetInstaller({ root, state, t, signal, listPacks, importPack,
    commit, refreshLibrary, library, modals, isBusy, isDisposed, beforeOpen, setBusy, renderLayers }) {
    const operations = new Map();
    let activeModal;
    const limit = () => state.limits.maxAssets || 256;
    function open() {
        if (isBusy() || state.preview || isDisposed()) return;
        beforeOpen();
        if (modals.current) return;
        const modal = root.querySelector('[data-builder-module-packs-template]').content.firstElementChild.cloneNode(true);
        const find = selector => modal.querySelector(selector);
        const form = find('form'), select = find('[data-builder-module-pack-select]');
        const alert = find('[role=alert]'), status = find('[role=status]');
        const submit = find('[data-builder-module-pack-submit]'), reload = find('[data-builder-module-pack-reload]');
        const local = new AbortController(), listen = { signal: local.signal };
        let packs = [], loading = false, working = false, installed = false;
        const chosen = () => packs[Number(select.value)];
        const key = pack => JSON.stringify([pack.moduleId, pack.version, pack.id]);
        const alive = () => !local.signal.aborted && !isDisposed();
        function fail(message) { alert.textContent = message; alert.hidden = false; alert.focus(); }
        function controls() {
            select.disabled = loading || working || !packs.length;
            submit.disabled = loading || working || !chosen() || installed;
            reload.disabled = loading || working;
            for (const control of modal.querySelectorAll('[data-builder-module-pack-close]')) control.disabled = working;
            form.setAttribute('aria-busy', String(loading || working));
        }
        function link(selector, value) {
            const element = find(selector);
            let url;
            try { url = new URL(value); } catch { /* Missing or invalid links stay hidden. */ }
            element.hidden = !url || !['https:', 'http:'].includes(url.protocol);
            if (!element.hidden) element.href = url.href;
            else element.removeAttribute('href');
        }
        function details() {
            const pack = chosen(); installed = false;
            find('[data-builder-module-pack-details]').hidden = !pack;
            if (pack) {
                find('[data-builder-module-pack-credit]').textContent = [pack.author, pack.license].filter(Boolean).join(' · ');
                find('[data-builder-module-pack-origin]').textContent = [pack.moduleId, pack.version].filter(Boolean).join(' · ');
                find('[data-builder-module-pack-count]').textContent = t('{count} images', { count: pack.assetCount });
                link('[data-builder-module-pack-source]', pack.source);
                link('[data-builder-module-pack-license]', pack.licenseUrl);
            }
            submit.textContent = t('Install selected pack'); controls();
        }
        async function load() {
            if (loading || working) return;
            loading = true; alert.hidden = true; status.textContent = t('Loading module packs…'); controls();
            try {
                const response = await listPacks({ signal: local.signal });
                if (!alive()) return;
                packs = response.packs || [];
                select.replaceChildren(...packs.map((pack, index) => new Option(`${pack.name} · ${pack.moduleId}`, String(index))));
                select.value = packs.length ? '0' : '';
                status.textContent = packs.length ? '' : t('No image packs are available from active modules.');
                details();
            } catch (cause) {
                if (alive() && cause.name !== 'AbortError') {
                    status.textContent = ''; fail(t('Could not load module packs. Retry to refresh the list.') + '\n' + t(cause.message));
                }
            } finally { loading = false; if (alive()) controls(); }
        }
        select.addEventListener('change', () => { alert.hidden = true; status.textContent = ''; details(); }, listen);
        reload.addEventListener('click', load, listen);
        for (const control of modal.querySelectorAll('[data-builder-module-pack-close]')) {
            control.addEventListener('click', () => { if (!working) modal.close(); }, listen);
        }
        modal.addEventListener('close', () => {
            local.abort(); if (modals.current === modal) modals.current = null;
            if (activeModal === modal) activeModal = null;
        }, { once: true });
        signal.addEventListener('abort', () => modal.close(true), { once: true, signal: local.signal });
        form.addEventListener('submit', async event => {
            event.preventDefault();
            const pack = chosen();
            if (!pack || working || loading || installed || isBusy() || !alive()) return;
            let operation = operations.get(key(pack));
            const available = Math.max(0, limit() - state.document.assets.length);
            const present = new Set(state.document.assets.map(asset => asset.assetId));
            const known = new Set(state.assets.filter(asset => {
                const origin = asset.builder?.pack;
                return present.has(asset.id) && origin?.moduleId === pack.moduleId
                    && origin.version === pack.version && origin.id === pack.id;
            }).map(asset => asset.id));
            const needed = Math.max(0, pack.assetCount - known.size);
            if (!operation?.response && needed > available) {
                fail(t('This pack needs {count} asset slots; this project has {available} available. Choose a smaller pack or remove unused assets.',
                    { count: needed, available })); return;
            }
            if (!operation) {
                operation = { requestId: crypto.randomUUID(), response: null };
                operations.set(key(pack), operation);
            }
            working = true; alert.hidden = true; setBusy(true); controls();
            submit.textContent = t('Installing…'); status.textContent = t('Installing module pack…');
            try {
                if (!operation.response) operation.response = await importPack(
                    { moduleId: pack.moduleId, packId: pack.id }, operation.requestId, { signal: local.signal });
                if (!alive()) return;
                const additions = moduleAssetPlan(state.document.assets, operation.response, limit());
                const existing = new Set(state.assets.map(asset => asset.id));
                state.assets.push(...operation.response.assets.filter(asset => !existing.has(asset.id)));
                if (additions.length) { state.document.assets.push(...additions); commit(); }
                await refreshLibrary();
                if (!alive()) return;
                installed = true;
                const first = operation.response.classifications[0];
                if (first) {
                    const actual = state.document.assets.find(asset => asset.assetId === first.assetId);
                    state.libraryRole = actual.role; state.libraryFilter = actual.role;
                    state.libraryCollection = actual.collection || ''; state.libraryOpen = true;
                    const search = root.querySelector('[data-builder-search]'); if (search) search.value = '';
                }
                status.textContent = t('Installed {count} images in this project.', { count: operation.response.assets.length });
            } catch (cause) {
                if (alive() && cause.name !== 'AbortError') {
                    fail(t('Could not finish installing this module pack. Retry to continue safely.') + '\n' + t(cause.message));
                    status.textContent = '';
                }
            } finally {
                working = false;
                if (alive()) {
                    setBusy(false); controls(); submit.textContent = t(installed ? 'Install selected pack' : 'Retry installation');
                    library.renderAssets(); renderLayers();
                }
            }
        }, listen);
        modals.current = modals.mount(modal, { canClose: () => !working }); activeModal = modal;
        controls(); void load();
    }
    root.querySelector('[data-builder-module-packs]')?.addEventListener('click', open, { signal });
    return { open, dispose() { activeModal?.close(true); operations.clear(); } };
}
