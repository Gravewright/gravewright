// The table's PDF reader: journals and api.pdf use the same one, over a local PDF.js.
const VENDOR = '/static/gravewright_journals/vendor/';
// The largest page image a browser reliably draws.
const MAX_PIXELS = 16_000_000;
let library;

/** PDF.js, loaded on the first document. */
export function pdfLibrary() {
    return library ??= import('./vendor/pdf.mjs').then(lib => {
        lib.GlobalWorkerOptions.workerSrc = VENDOR + 'pdf.worker.mjs';
        return lib;
    }).catch(error => { library = undefined; throw error; });
}

/** Opens `{ url }` or `{ data }`. The answer's destroy() also stops its worker. */
export async function openPdf(source, signal) {
    const lib = await pdfLibrary();
    signal?.throwIfAborted();
    const loading = lib.getDocument({ ...source, isEvalSupported: false }), stop = () => void loading.destroy();
    signal?.addEventListener('abort', stop, { once: true });
    try { return { document: await loading.promise, destroy: () => { signal?.removeEventListener('abort', stop); return loading.destroy(); } }; }
    catch (error) { stop(); signal?.throwIfAborted(); throw error; }
}

export const pageText = content => content.items.map(item => (item.str ?? '') + (item.hasEOL ? '\n' : '')).join('');
/** Text as the search compares it: without case, accents or line breaks. */
export const searchable = text => text.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/\s+/g, ' ').trim();

/** The pages of `document` that contain `query`; `texts` keeps the pages already read. */
export async function searchPdf(document, query, texts, signal) {
    const needle = searchable(query), found = [];
    if (!needle) return found;
    for (let number = 1; number <= document.numPages; number++) {
        if (!texts.has(number)) texts.set(number, searchable(pageText(await (await document.getPage(number)).getTextContent())));
        signal?.throwIfAborted();
        if (texts.get(number).includes(needle)) found.push(number);
    }
    return found;
}

/** Draws one page `scale` times its size in a new canvas. */
export async function drawPage(page, scale, doc, started) {
    const viewport = page.getViewport({ scale });
    const ratio = Math.min(doc.defaultView?.devicePixelRatio || 1, 2, Math.sqrt(MAX_PIXELS / (viewport.width * viewport.height)));
    const canvas = doc.createElement('canvas');
    canvas.width = Math.floor(viewport.width * ratio);
    canvas.height = Math.floor(viewport.height * ratio);
    canvas.style.width = viewport.width + 'px';
    canvas.style.height = viewport.height + 'px';
    const task = page.render({ canvasContext: canvas.getContext('2d'), viewport, transform: [ratio, 0, 0, ratio, 0, 0] });
    started?.(task);
    await task.promise;
    return canvas;
}

/**
 * Puts a reader in `host`. `load(signal, progress)` answers `{ url }` or `{ data, file }`.
 * `fit` opens the pages as wide as the reader; otherwise at their own size.
 */
export function createPdfReader(host, { title, section, load, page = 1, fit = false, download, onPage }) {
    const scope = new AbortController(), { signal } = scope;
    const part = name => section.querySelector(name), button = name => part(`[data-pdf=${name}]`);
    const canvasHost = part('.journal-pdf__canvas'), error = part('[role=alert]'), count = part('[data-pdf-count]'), number = part('[data-pdf-page]');
    const texts = new Map();
    let opened, task, generation = 0, zoom = fit ? null : 1, scale = 1, matches = [], match = 0, search, width = 0, link;
    host.append(section);
    section.setAttribute('aria-label', title);
    part('strong').textContent = title;
    part('strong').setAttribute('translate', 'no');
    const fail = text => { error.hidden = false; error.textContent = text; };
    const inside = value => Math.min(opened.document.numPages, Math.max(1, value));
    const showMatch = () => { button('match').hidden = !matches.length; button('match').textContent = `${match + 1}/${matches.length}`; };

    async function render() {
        const current = ++generation;
        task?.cancel();
        if (!opened) return;
        const pages = opened.document.numPages;
        count.textContent = `${page} / ${pages}`;
        number.max = pages; number.value = page;
        button('prev').disabled = page <= 1;
        button('next').disabled = page >= pages;
        error.hidden = true;
        try {
            const shown = await opened.document.getPage(page);
            if (signal.aborted || current !== generation) return;
            width = canvasHost.clientWidth;
            scale = zoom ?? (width ? Math.min(8, width / shown.getViewport({ scale: 1 }).width) : 1);
            const canvas = await drawPage(shown, scale, host.ownerDocument, started => { task = started; });
            if (signal.aborted || current !== generation) return;
            canvasHost.replaceChildren(canvas);
        } catch (reason) {
            if (!signal.aborted && current === generation && reason.name !== 'RenderingCancelledException') fail('Could not render this page.');
        }
    }
    function goTo(value) {
        if (!opened) { page = value; return Promise.resolve(); }
        const next = inside(value), changed = next !== page;
        page = next;
        if (changed) { canvasHost.scrollTop = 0; onPage?.(page); }
        return render();
    }
    section.addEventListener('click', event => {
        const action = event.target.closest('[data-pdf]')?.dataset.pdf;
        if (!action || !opened) return;
        if (action === 'prev') void goTo(page - 1);
        if (action === 'next') void goTo(page + 1);
        if (action === 'out' || action === 'in') { zoom = action === 'in' ? Math.min(8, scale * 1.25) : Math.max(.1, scale * .8); void render(); }
        if (action === 'match' && matches.length) { match = (match + 1) % matches.length; showMatch(); void goTo(matches[match]); }
    });
    number.addEventListener('change', () => { if (opened && Number.isInteger(number.valueAsNumber)) void goTo(number.valueAsNumber); else number.value = page; });
    part('form').addEventListener('submit', async event => {
        event.preventDefault();
        if (!opened) return;
        search?.abort();
        const own = search = new AbortController(), input = part('input[type=search]');
        matches = []; match = 0; error.hidden = true; showMatch();
        if (!input.value.trim()) return;
        section.setAttribute('aria-busy', 'true');
        try {
            const found = await searchPdf(opened.document, input.value, texts, AbortSignal.any([signal, own.signal]));
            matches = found; showMatch();
            if (found.length) await goTo(found[0]); else fail('No results found.');
        } catch { if (!signal.aborted && !own.signal.aborted) fail('Could not open the PDF.'); }
        finally { if (search === own) section.removeAttribute('aria-busy'); }
    });
    // A page as wide as its reader follows the reader's size.
    let timer;
    const observer = fit ? new ResizeObserver(() => {
        clearTimeout(timer);
        timer = setTimeout(() => { if (zoom === null && canvasHost.clientWidth && canvasHost.clientWidth !== width) void render(); }, 120);
    }) : undefined;
    observer?.observe(canvasHost);

    const progress = value => { count.textContent = value === undefined ? '' : `${Math.floor(value * 100)} %`; };
    section.setAttribute('aria-busy', 'true');
    const ready = (async () => {
        try {
            const { file, ...source } = await load(signal, progress);
            signal.throwIfAborted();
            opened = await openPdf(source, signal);
            if (download && file) {
                const save = part('[data-pdf-download]');
                link = URL.createObjectURL(file);
                save.href = link; save.download = download; save.hidden = false;
            }
            page = inside(page);
            await render();
            signal.throwIfAborted();
        } catch (reason) {
            if (!signal.aborted) { count.textContent = ''; fail('Could not open the PDF.'); }
            throw reason;
        } finally { section.removeAttribute('aria-busy'); }
    })();
    ready.catch(() => {});
    return {
        ready, goTo,
        get page() { return page; },
        get pages() { return opened?.document.numPages ?? 0; },
        close() {
            if (signal.aborted) return;
            scope.abort(); search?.abort(); generation++; task?.cancel();
            clearTimeout(timer); observer?.disconnect();
            if (link) URL.revokeObjectURL(link);
            void opened?.destroy();
            section.remove();
        },
    };
}

/** The PDF page of a journal. */
export async function pdfView(host, assetId, title, clone, ticket) {
    const url = ticket ? `/game/handouts/presentation/${encodeURIComponent(ticket)}/asset/${assetId}` : `/game/journal/asset/${assetId}`;
    const reader = createPdfReader(host, { title, section: clone('pdf'), load: async () => ({ url }) });
    return () => reader.close();
}
