import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { mountModal } from '/static/gravewright_table/modal.js';
import { search as filter } from './model.js';

/** Choose, upload or remove a campaign image; `choose` receives an image ID or null. */
export function pickImage(api, current, choose) {
  const t = createTranslator().t, scope = new AbortController(), { signal } = scope;
  const node = (tag, className, text) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  };
  const modal = node('section', 'table-modal-window trade-images');
  modal.dataset.movable = ''; modal.dataset.windowKey = 'trade-image';
  const header = node('header'), title = node('strong', '', t('Image')), close = node('button', '', '×');
  header.dataset.moveHandle = ''; close.type = 'button'; close.dataset.close = '';
  close.setAttribute('aria-label', t('Close')); close.onclick = () => modal.close();
  modal.setAttribute('aria-label', t('Image')); header.append(title, close);
  const bar = node('div', 'trade-images__bar'), query = node('input'), upload = node('label', 'trade-button', t('Upload'));
  query.type = 'search'; query.placeholder = t('Search'); query.setAttribute('aria-label', t('Search'));
  const file = node('input'); file.type = 'file'; file.accept = 'image/png,image/jpeg,image/webp'; file.className = 'trade-images__file';
  upload.append(file); bar.append(query, upload);
  if (current) {
    const remove = node('button', 'trade-button', t('Remove image'));
    remove.type = 'button'; remove.onclick = () => finish(null); bar.append(remove);
  }
  const error = node('p', 'trade-error'); error.setAttribute('role', 'alert'); error.hidden = true;
  const grid = node('div', 'trade-images__grid');
  modal.append(header, bar, error, grid);
  let images = [], busy = false;
  const fail = cause => { if (!signal.aborted) { error.textContent = t(cause.message); error.hidden = false; } };
  async function finish(id) {
    if (busy) return;
    busy = true;
    try { await choose(id); modal.close(true); } catch (cause) { fail(cause); } finally { busy = false; }
  }
  function render() {
    grid.replaceChildren(...filter(images, query.value, 200).map(image => {
      const button = node('button', 'trade-images__image'), picture = node('img');
      button.type = 'button'; button.title = image.name; button.setAttribute('aria-label', image.name);
      button.setAttribute('aria-pressed', String(image.id === current));
      picture.src = image.src; picture.alt = ''; picture.loading = 'lazy';
      button.append(picture); button.onclick = () => finish(image.id);
      return button;
    }));
    if (!grid.children.length) grid.append(node('p', 'trade-empty', t('No images.')));
  }
  query.oninput = render;
  file.onchange = async () => {
    if (!file.files[0] || busy) return;
    error.hidden = true; upload.setAttribute('aria-busy', 'true');
    try { const { id } = await api.library.upload({ file: file.files[0] }, { signal }); await finish(id); }
    catch (cause) { fail(cause); }
    finally { file.value = ''; upload.removeAttribute('aria-busy'); }
  };
  modal.addEventListener('close', () => scope.abort(), { once: true });
  mountModal(modal, { nested: true, canClose: () => !busy });
  api.library.state({}, { signal }).then(state => {
    images = state.assets.filter(asset => asset.kind === 'image'); if (!signal.aborted) render();
  }).catch(fail);
  return modal;
}
