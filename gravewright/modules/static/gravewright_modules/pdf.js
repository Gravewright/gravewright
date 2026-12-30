import { FRONTEND_CONTRACT } from './frontend-contract.js';
import { ModuleError } from './lifetime.js';
import { createPdfReader, drawPage, openPdf, pageText } from '/static/gravewright_journals/pdf.js';

const { pdfDocuments: MAX_DOCUMENTS } = FRONTEND_CONTRACT.modules.limits;
const invalid = message => { throw new ModuleError('invalid_data', message); };
const READER = ['source', 'page', 'download', 'onPage'];

function known(where, options, names) {
  if (!options || typeof options !== 'object') invalid(`${where} takes an object.`);
  for (const name of Object.keys(options)) if (!names.includes(name)) invalid(`${where} has no option "${name}".`);
}
const isPage = value => Number.isInteger(value) && value >= 1;
const isBytes = value => value instanceof Blob || value instanceof ArrayBuffer || ArrayBuffer.isView(value);

/** Checks a source before anything opens and answers how to read it. */
function readSource(where, source, url) {
  if (isBytes(source)) return { name: source.name, file: source instanceof Blob ? source : new Blob([source], { type: 'application/pdf' }) };
  if (typeof source !== 'string' || !source) invalid(`${where} takes a path in the package, an address of this site or the bytes of a PDF.`);
  const name = path => decodeURIComponent(path.split('/').at(-1));
  if (!source.startsWith('/') && !/^[a-z][a-z0-9+.-]*:/i.test(source)) return { name: name(source), url: url(source) };
  const address = new URL(source, location.origin);
  if (address.origin !== location.origin || !/^https?:$/.test(address.protocol)) invalid(`${where}: the address is of another site.`);
  return { name: name(address.pathname), url: address.href };
}

/** What went wrong, in the API's codes. */
function failure(error) {
  if (error instanceof ModuleError) return error;
  if (error?.name === 'AbortError') return new ModuleError('cancelled');
  if (['InvalidPDFException', 'PasswordException', 'FormatError'].includes(error?.name)) return new ModuleError('invalid_data', 'This file is not a PDF that can be read.');
  return new ModuleError('unavailable', error?.message);
}

/** api.pdf for one module: the reader of the table and the content of a document. */
export function createPdf({ module, url, download, screen, report }) {
  const { life } = module;
  let open = 0;
  const take = where => {
    if (open >= MAX_DOCUMENTS) throw new ModuleError('limit', `${where}: a module keeps up to ${MAX_DOCUMENTS} PDFs open.`);
    open++;
    let free = false;
    return () => { if (!free) { free = true; open--; } };
  };
  const fetchFile = async (source, signal, progress) => source.file ?? download(source.url, signal, progress);

  function mount(where, root, title, options) {
    const { page = 1, download: save = false, onPage } = options, source = readSource(where, options.source, url);
    if (!isPage(page)) invalid(`${where}: "page" starts at 1.`);
    if (typeof save !== 'boolean') invalid(`${where}: "download" is true or false.`);
    if (onPage !== undefined && typeof onPage !== 'function') invalid(`${where}: "onPage" is a function.`);
    const free = take(where);
    const reader = createPdfReader(root, { title: title ?? source.name ?? 'PDF', page, fit: true, download: save && (source.name || 'document.pdf'),
      section: document.querySelector('#journal-pdf').content.firstElementChild.cloneNode(true),
      onPage: value => { try { onPage?.(value); } catch (error) { report(error); } },
      async load(signal, progress) {
        const file = await fetchFile(source, signal, progress);
        return { file, data: await file.arrayBuffer() };
      } });
    let unlink = () => {};
    const remove = () => { unlink(); free(); reader.close(); };
    unlink = life.link(remove);
    const ready = life.wait(() => reader.ready.then(() => {}).catch(error => { throw failure(error); }));
    ready.catch(() => {});
    return { reader, remove, ready };
  }
  const turn = (where, value) => { if (!isPage(value)) invalid(`${where}: a page is a number from 1.`); return value; };

  return Object.freeze({
    /** A window with the table's reader. */
    open(options) {
      life.check();
      known('api.pdf.open', options, [...READER, 'title', 'width', 'onClose']);
      const { title, width = 900, onClose, ...rest } = options;
      let shown;
      const view = screen.window({ title, width, onClose, render(root) {
        root.classList.add('gw-module-window__body--pdf');
        shown = mount('api.pdf.open', root, title, rest);
        return shown.remove;
      } }).open();
      const handle = Object.freeze({
        get isOpen() { return view.isOpen; }, get page() { return shown.reader.page; }, get pages() { return shown.reader.pages; },
        get ready() { return shown.ready; },
        goTo: value => shown.reader.goTo(turn('goTo', value)), open() { view.open(); return handle; }, close: () => view.close(),
        style: (...given) => { view.style(...given); return handle; },
      });
      return handle;
    },
    /** The same reader inside an element of the module. */
    show(root, options) {
      life.check();
      if (root?.nodeType !== 1) invalid('api.pdf.show takes an element.');
      const given = typeof options === 'string' || isBytes(options) ? { source: options } : options;
      known('api.pdf.show', given, [...READER, 'title']);
      const { title, ...rest } = given, shown = mount('api.pdf.show', root, title, rest);
      const handle = Object.freeze({
        get page() { return shown.reader.page; }, get pages() { return shown.reader.pages; },
        goTo: value => shown.reader.goTo(turn('goTo', value)), ready: shown.ready, remove: shown.remove,
      });
      return handle;
    },
    /** The content of a PDF, for a module that draws its own reader. */
    async read(given) {
      life.check();
      const source = readSource('api.pdf.read', given, url), free = take('api.pdf.read'), scope = new AbortController();
      let opened, unlink = () => {};
      const close = () => { unlink(); free(); scope.abort(); void opened?.destroy(); };
      unlink = life.link(close);
      // After close() nothing answers: every question ends as cancelled.
      const run = work => life.wait(signal => Promise.resolve(work(signal)).catch(error => { throw failure(error); }), scope.signal);
      try {
        opened = await run(async signal => openPdf({ data: await (await fetchFile(source, signal)).arrayBuffer() }, signal));
      } catch (error) { close(); throw error; }
      const { document: pdf } = opened;
      const page = value => { if (!isPage(value) || value > pdf.numPages) invalid(`This PDF has pages 1 to ${pdf.numPages}.`); return pdf.getPage(value); };
      return Object.freeze({
        pages: pdf.numPages, close,
        text: value => run(async () => pageText(await (await page(value)).getTextContent())),
        draw: (value, { width = 800 } = {}) => run(async () => {
          if (!Number.isFinite(width) || width < 16 || width > 4096) invalid('draw: "width" goes from 16 to 4096.');
          const shown = await page(value);
          return drawPage(shown, width / shown.getViewport({ scale: 1 }).width, document);
        }),
      });
    },
  });
}
