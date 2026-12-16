import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { effect, filtered, mergePatch } from '/static/gravewright_web/vendor/datastar-1.0.3.js';
import { bindEscape } from '/static/gravewright_web/escape.js';

const detachedWindows = new WeakMap();

export function openDetachedWindow({url = 'about:blank', width = 420, height = 754, source = window} = {}) {
  const left = Math.round(source.screenX + Math.max(0, (source.innerWidth - width) / 2));
  const top = Math.round(source.screenY + Math.max(0, (source.innerHeight - height) / 2));
  const features = `popup=yes,toolbar=no,location=no,menubar=no,status=no,scrollbars=yes,resizable=yes,width=${width},height=${height},left=${left},top=${top}`;
  return source.open(url, '_blank', features);
}

export function restoreWindow(element) {
  element.classList.remove('game-panel--minimized', 'journal-window--minimized', 'gw-window--minimized');
  element.removeAttribute('data-window-minimized');
  const body = element.querySelector('.gw-window__body');
  if (body) body.hidden = false;
}

export function detachWindow(element, id, title, {width = 420, height = 754} = {}) {
  const existing = detachedWindows.get(element);
  if (existing && !existing.closed) { existing.focus(); return existing; }
  const source = element.ownerDocument;
  if (source !== document) {
    source.defaultView.focus();
    return source.defaultView;
  }
  const child = openDetachedWindow({source:source.defaultView, width, height});
  const error = element.querySelector('[data-window-error]');
  error?.remove();
  if (!child) {
    const message = source.createElement('p');
    message.dataset.windowError = '';
    message.setAttribute('role', 'alert');
    message.textContent = createTranslator().t('The window could not open. Allow pop-ups for this site and try again.');
    element.append(message);
    return;
  }
  detachedWindows.set(element, child);
  child.name = `gravewright-${id}-${crypto.randomUUID()}`;
  const target = child.document;
  bindEscape(target);
  target.title = title;
  target.documentElement.lang = source.documentElement.lang;
  target.documentElement.dataset.renderProfile = source.documentElement.dataset.renderProfile || 'performance';
  for (const style of source.querySelectorAll('style,link[rel=stylesheet]'))
    target.head.append(style.cloneNode(true));
  target.body.className = source.body.className + ' game-table game-detached';
  target.body.style.margin = '0';
  const backdrop = element.closest('.house-menu-scrim,.gw-table-modal,.module-catalog__browser');
  backdrop?.classList.add('gw-frame-overlay--detached');
  const marker = source.createComment('detached-window');
  // Native widgets keep updating this same window through its portal slot.
  marker._gravewrightDetachedWindow = element;
  restoreWindow(element);
  const detachedClass = element.classList.contains('journal-window') ? 'journal-window--detached' : element.classList.contains('gw-window') ? 'gw-window--detached' : element.classList.contains('dice-tray') ? 'dice-tray--detached' : 'game-panel--detached';
  element.classList.add(detachedClass, 'gw-frame--detached');
  element.classList.remove('gw-frame--minimized');
  element.resume?.();
  element.suspend?.();
  element.replaceWith(marker);
  target.body.append(element);
  element.dispatchEvent(new CustomEvent('gravewright:window-document'));
  let returned = false, stopSignals = () => {};
  // Datastar disposes bindings when nodes leave the source document. A popup
  // gets its own runtime and shares the host's signals through a same-origin bridge.
  const reactive = [...element.querySelectorAll('*'), element].some(node =>
    [...node.attributes].some(attr => /^data-(on:|bind|show|text|signals|class|attr:)/.test(attr.name)));
  if (reactive) {
    child.gravewrightInside = source.defaultView.gravewrightInside;
    child.gravewrightDetached = {
      matchesHostType: (name, value) => value instanceof source.defaultView[name],
      snapshot: () => filtered(),
      change: value => mergePatch(value),
      ready: update => {
        let previous;
        stopSignals = effect(() => {
          const serialized = JSON.stringify(filtered());
          if (serialized === previous) return;
          previous = serialized;
          queueMicrotask(() => { if (!returned && !child.closed) update(JSON.parse(serialized)); });
        });
      },
    };
    const runtime = target.createElement('script');
    runtime.type = 'module'; runtime.src = '/static/gravewright_web/detached-runtime.js';
    target.head.append(runtime);
  }
  const reset = () => { child.resizeTo(width, height); };
  const closed = () => { void restore().then(() => child.close()); };
  element.addEventListener('gravewright:window-reset', reset);
  element.addEventListener('close', closed);
  const returnToHost = event => {
    if (!event.target.closest('[data-frame-action=detach]')) return;
    event.preventDefault(); event.stopImmediatePropagation(); closed();
  };
  element.addEventListener('click', returnToHost, true);
  const close = event => {
    if (event.target.closest('[data-map-panel=close],[data-actor-panel=close],[data-journal-directory=close],[data-visibility-action=close]'))
      source.defaultView.setTimeout(closed, 0);
  };
  element.addEventListener('click', close);
  const restore = async () => {
    if (returned) return;
    returned = true;
    clearInterval(timer); stopSignals();
    source.defaultView.removeEventListener('pagehide', sourceClosed);
    backdrop?.classList.remove('gw-frame-overlay--detached', 'gw-frame-overlay--minimized');
    element.removeEventListener('gravewright:window-reset', reset);
    element.removeEventListener('close', closed);
    element.removeEventListener('click', returnToHost, true);
    detachedWindows.delete(element);
    element.removeEventListener('click', close);
    const retained = !!element.parentNode;
    // Let the popup runtime dispose its bindings before the host binds the
    // same nodes again. Two live data-text observers otherwise fight forever.
    if (retained) element.remove();
    await Promise.resolve();
    element.classList.remove(detachedClass, 'gw-frame--detached');
    if (marker.isConnected) {
      if (retained) marker.replaceWith(element);
      else marker.remove();
    }
    element.dispatchEvent(new CustomEvent('gravewright:window-document'));
    element.resume?.();
    if (!retained) element.dispatchEvent(new CustomEvent('gravewright:window-dispose'));
  };
  const timer = setInterval(() => { if (child.closed) restore(); else if (!element.isConnected || element.hidden || !marker.isConnected || (backdrop && source.defaultView.getComputedStyle(backdrop).display === 'none')) closed(); }, 300);
  const sourceClosed = () => child.close();
  source.defaultView.addEventListener('pagehide', sourceClosed, {once:true});
  child.addEventListener('pagehide', restore, {once: true});
  child.focus();
  return child;
}
