// Shared chrome preserves each window's native buttons and close lifecycle.
import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { requestSurfaceClose } from './escape.js';
import { detachWindow } from '/static/gravewright_table/window-controls.js';

const translator = createTranslator();
const frames = new WeakMap();
const actions = ['reset', 'detach', 'minimize', 'close'];
const labels = ['Reset window layout', 'Detach window', 'Minimize', 'Close'];
const glyphs = ['↺', '⤢', '−', '×'];
export const windowSurfaces = '[data-movable],[data-tool-palette],[role=dialog],[role=alertdialog]';

export function mountWindowFrame(element) {
    if (frames.has(element)) return;
    const doc = element.ownerDocument;
    let header = element.querySelector('header');
    const generatedHeader = !header || header.closest(windowSurfaces) !== element;
    if (generatedHeader) {
        header = doc.createElement('header');
        const title = element.querySelector(':scope > h1,:scope > h2,:scope > h3') || doc.createElement('strong');
        const labelled = element.getAttribute('aria-labelledby');
        if (!title.textContent) title.textContent = (labelled && doc.getElementById(labelled)?.textContent) || element.getAttribute('aria-label') || element.querySelector('h1,h2,h3,strong')?.textContent || '';
        header.append(title); element.prepend(header);
    }
    if (header.querySelector(':scope > p')) {
        const heading = doc.createElement('div'); heading.className = 'gw-frame__heading';
        [...header.children].filter(node => node.matches('p,h1,h2,h3')).forEach(node => heading.append(node));
        header.prepend(heading);
    }
    header.classList.add('gw-frame__header');
    element.classList.add('gw-frame');
    element.setAttribute('data-movable', '');
    for (let node = header; node && node !== element; node = node.parentElement) node.classList.add('gw-frame__header-path');
    const native = action => [...element.querySelectorAll('button')].find(button =>
        !button.hasAttribute('data-frame-action') && button.closest(windowSurfaces) === element &&
        [...button.attributes].some(attr => attr.name.startsWith('data-') && attr.value === action))
        || (action === 'close' ? element.querySelector('[data-close],.gw-table-modal__close,.directory-dialog__close,.house-menu__close') || [...element.querySelectorAll('header button')].find(button => /^(close|fechar|cerrar)\b/i.test(button.getAttribute('aria-label') || '')) : null);
    const originals = actions.map(native);
    // Moving a focused button into the frame's controls drops its focus.
    const focused = doc.activeElement;
    const host = header.querySelector('.gw-window__controls') || doc.createElement('span');
    host.classList.add('gw-frame__controls'); header.append(host);
    const backdrop = element.closest('.house-menu-scrim,.gw-table-modal,.module-catalog__browser');
    const generated = [];
    // The home pages declare plain dialogs, whose only control is Close.
    const offered = action => action === 'close' || doc.documentElement.dataset.windowControls !== 'close';
    const buttons = actions.map((action, index) => {
        const button = originals[index] || doc.createElement('button');
        if (!originals[index]) { generated.push(button); button.dataset.windowAction = action; button.type = 'button'; button.textContent = glyphs[index]; }
        button.textContent = glyphs[index]; button.dataset.frameAction = action; if (action === 'close' && !originals[index]) button.dataset.frameGeneratedClose = '';
        if (offered(action)) host.append(button); else button.remove();
        return button;
    });
    if (originals.includes(focused)) focused.focus({ preventScroll: true });
    const isMinimized = () => element.hasAttribute('data-window-minimized') || [...element.classList].some(name => name.endsWith('--minimized')) || (element.classList.contains('dice-tray') && element.querySelector('form')?.hidden);
    function translate() {
        buttons.forEach((button, index) => {
            const label = index === 2 && isMinimized() ? 'Restore' : labels[index];
            button.title = translator.t(label); button.setAttribute('aria-label', translator.t(label));
        });
    }
    const stopLanguage = translator.onChange(translate); translate();
    // Native widgets reconcile their markup while the shared frame owns the
    // chrome. Shape the next header before reconciliation, keeping live native
    // handlers and the same four buttons instead of rebuilding the frame.
    header._gravewrightFrameTemplate = fresh => {
        if (header.querySelector(':scope > .gw-frame__heading') && fresh.querySelector(':scope > p')) {
            const heading = doc.createElement('div'); heading.className = 'gw-frame__heading';
            [...fresh.children].filter(node => node.matches('p,h1,h2,h3')).forEach(node => heading.append(node));
            fresh.prepend(heading);
        }
        const nextHost = host.cloneNode(false);
        actions.forEach((action, index) => {
            if (!offered(action)) return;
            const candidate = originals[index] && [...fresh.querySelectorAll('button')].find(button =>
                [...button.attributes].some(attr => attr.name.startsWith('data-') && attr.value === action)
                || action === 'close' && (button.matches('[data-close],.gw-table-modal__close,.directory-dialog__close,.house-menu__close')
                    || /^(close|fechar|cerrar)\b/i.test(button.getAttribute('aria-label') || '')));
            const next = candidate || buttons[index].cloneNode(true);
            next.textContent = buttons[index].textContent;
            next.dataset.frameAction = action;
            next.title = buttons[index].title;
            next.setAttribute('aria-label', buttons[index].getAttribute('aria-label'));
            nextHost.append(next);
        });
        fresh.querySelector(':scope > .gw-frame__controls,:scope > .gw-window__controls')?.remove();
        fresh.append(nextHost);
    };
    if (generatedHeader) element._gravewrightFrameTemplate = fresh => {
        const title = fresh.querySelector(':scope > h1,:scope > h2,:scope > h3');
        if (title) {
            const current = header.querySelector('h1,h2,h3,strong');
            if (current) current.textContent = title.textContent;
            title.remove();
        }
        const nextHeader = header.cloneNode(true);
        nextHeader._gravewrightFrameStatic = true;
        fresh.prepend(nextHeader);
    };
    let wasMinimized = isMinimized();
    const observer = new MutationObserver(() => {
        const current = isMinimized();
        if (current !== wasMinimized) { wasMinimized = current; buttons[2].textContent = current ? '□' : '−'; translate(); }
    });
    observer.observe(element, {attributes:true, subtree:true, attributeFilter:['class','hidden','data-window-minimized']});
    const click = event => {
        const button = event.target.closest('[data-frame-action]');
        if (!button || !host.contains(button)) return;
        const action = button.dataset.frameAction;
        if (action === 'minimize' && (!originals[2] || typeof element.suspend === 'function')) {
            event.preventDefault(); event.stopImmediatePropagation();
            if (!isMinimized() && element.ownerDocument.defaultView.getComputedStyle(element).position === 'fixed') {
                const box = element.getBoundingClientRect();
                Object.assign(element.style, {left:`${box.left}px`,top:`${box.top}px`,right:'auto',bottom:'auto',transform:'none',width:`${box.width}px`});
            }
            const minimized = element.classList.toggle('gw-frame--minimized');
            element.toggleAttribute('data-window-minimized', minimized);
            backdrop?.classList.toggle('gw-frame-overlay--minimized', minimized);
            if (minimized) element.suspend?.({hide:false}); else element.resume?.();
            button.textContent = minimized ? '□' : '−'; translate();
        } else if (action === 'detach' && !originals[1]) {
            detachWindow(element, element.id || 'modal', header.textContent.trim(), {width:Math.max(320,element.offsetWidth),height:Math.max(200,element.offsetHeight)});
        } else if (action === 'close' && !originals[3]) requestSurfaceClose(element);
        else if (action === 'reset') {
            if (isMinimized()) buttons[2].click();
            element.classList.remove('gw-frame--minimized'); element.removeAttribute('data-window-minimized'); backdrop?.classList.remove('gw-frame-overlay--minimized'); element.resume?.(); if (!originals[2]) buttons[2].textContent = '−'; translate();
            element.dispatchEvent(new CustomEvent('gravewright:window-reset'));
        }
    };
    host.addEventListener('click', click, true);
    // Detaching a window or bringing it back moves it to another document, which
    // drops its focus. Leave the focus alone when that page is already in use.
    const refocus = () => {
        const page = element.ownerDocument;
        if (element.isConnected && page.activeElement === page.body) buttons[1].focus({ preventScroll: true });
    };
    element.addEventListener('gravewright:window-document', refocus);
    const dispose = () => { element.removeEventListener('gravewright:window-dispose', dispose); element.removeEventListener('gravewright:window-document', refocus); observer.disconnect(); stopLanguage(); host.removeEventListener('click', click, true); delete header._gravewrightFrameTemplate; if (generatedHeader) delete element._gravewrightFrameTemplate; generated.forEach(button => button.remove()); originals.filter(Boolean).forEach(button => button.removeAttribute('data-frame-action')); frames.delete(element); };
    frames.set(element, dispose); element.addEventListener('gravewright:window-dispose', dispose);
}

export function unmountWindowFrame(element) { frames.get(element)?.(); }
