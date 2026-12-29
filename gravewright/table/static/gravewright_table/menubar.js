import { registerEscapeClose } from '/static/gravewright_web/escape.js';

/** Shared presentation: native buttons retain permissions, shortcuts and handlers. */
export function mountMenubar(table) {
    const bar = table.querySelector('.game-menubar');
    if (!bar) return () => {};
    const abort = new AbortController(), { signal } = abort;
    const more = bar.querySelector('[data-menubar-more]'), menu = bar.querySelector('[data-menubar-menu]');
    const audio = bar.querySelector('[data-menubar-audio-toggle]'), popover = bar.querySelector('[data-menubar-audio-popover]');
    // Modules add and remove layer buttons while the table is open.
    let layers, actions, sources;
    function readButtons() {
        layers = [...bar.querySelectorAll('[data-menubar-shortcut^="layer-"]')];
        actions = [...bar.querySelectorAll('[data-menubar-overflow-action]')];
        sources = [...layers, ...actions];
    }
    readButtons();
    const logo = bar.querySelector('.game-menubar__logo'), house = table.querySelector('.house-menu');
    bar.querySelector('.game-menubar__settings').addEventListener('click', () => logo.click(), { signal });
    // Both entry points use the existing House modal and share its keyboard focus.
    let houseOpen = false, houseOrigin;
    const houseVisible = () => house?.ownerDocument === document && house.getClientRects().length > 0;
    const houseControls = () => [...house.querySelectorAll('button,input,select,textarea,a[href],[tabindex]')]
        .filter(node => !node.disabled && node.tabIndex >= 0 && node.getClientRects().length);
    function houseFocus() {
        const visible = Boolean(houseVisible());
        if (visible && !houseOpen) {
            houseOrigin = document.activeElement;
            house.tabIndex = -1;
            (houseControls()[0] || house).focus();
        } else if (!visible && houseOpen) {
            (houseOrigin?.isConnected && houseOrigin.getClientRects().length ? houseOrigin : logo).focus();
        }
        houseOpen = visible;
    }
    const houseObserver = new MutationObserver(houseFocus);
    if (house?.parentElement) houseObserver.observe(house.parentElement, { attributes:true, attributeFilter:['style','hidden'] });
    document.addEventListener('keydown', event => {
        if (event.key !== 'Tab' || !houseVisible() || house.closest('[inert]')) return;
        if (document.activeElement?.closest('[aria-modal=true]') && !house.contains(document.activeElement)) return;
        const controls = houseControls(), first = controls[0] || house, last = controls.at(-1) || house;
        if (event.shiftKey && (document.activeElement === first || !house.contains(document.activeElement))) {
            event.preventDefault(); last.focus();
        } else if (!event.shiftKey && (document.activeElement === last || !house.contains(document.activeElement))) {
            event.preventDefault(); first.focus();
        }
    }, { capture:true, signal });
    houseFocus();
    let frame = 0, signature = '', disposed = false;
    const available = button => !button.hidden && !button.closest('[inert]');
    function closeMenu(focus = false) {
        menu.hidden = true; more.setAttribute('aria-expanded', 'false');
        if (focus && !more.hidden) more.focus();
    }
    function closeAudio(focus = false) {
        popover.hidden = true; audio.setAttribute('aria-expanded', 'false');
        if (focus) audio.focus();
    }
    const stopAudioEscape = registerEscapeClose(popover, () => {
        const mixer = popover.querySelector('.individual-audio__toggle[aria-expanded=true]');
        if (mixer) mixer.click();
        else closeAudio(true);
    });
    function placeMenu() {
        menu.style.left = `${Math.max(8, Math.min(more.getBoundingClientRect().left, innerWidth - menu.offsetWidth - 8))}px`;
    }
    function usedWidth() {
        const style = getComputedStyle(bar);
        const children = [...bar.children].filter(node => getComputedStyle(node).position !== 'fixed' && node.getClientRects().length);
        return children.reduce((width, node) => {
            const css = getComputedStyle(node);
            return width + node.getBoundingClientRect().width + (parseFloat(css.marginLeft) || 0) + (parseFloat(css.marginRight) || 0);
        }, 0) + Math.max(0, children.length - 1) * (parseFloat(style.columnGap) || 0)
            + parseFloat(style.paddingLeft) + parseFloat(style.paddingRight);
    }
    function layout() {
        frame = 0;
        if (disposed) return;
        readButtons();
        sources.forEach(button => button.removeAttribute('data-menubar-overflowed'));
        more.hidden = true;
        const active = layers.find(button => button.getAttribute('aria-pressed') === 'true') || layers[0];
        // Editing yields first, then inactive layers. Keep session controls at the right.
        const priority = [actions[0], ...layers.filter(button => button !== active).reverse(), ...actions.slice(1).reverse()].filter(Boolean);
        if (usedWidth() > bar.clientWidth + 1) {
            more.hidden = false;
            for (const button of priority) {
                if (usedWidth() <= bar.clientWidth + 1) break;
                if (available(button)) button.setAttribute('data-menubar-overflowed', '');
            }
        }
        const overflow = sources.filter(button => available(button) && button.hasAttribute('data-menubar-overflowed'));
        more.hidden = !overflow.length;
        const next = overflow.map(button => [button.getAttribute('aria-label'), button.title, button.disabled,
            button.getAttribute('aria-disabled'), button.getAttribute('aria-pressed'), button.getAttribute('aria-keyshortcuts')]);
        const key = JSON.stringify(next);
        if (signature !== key) {
            const focused = menu.contains(document.activeElement);
            signature = key;
            menu.replaceChildren(...overflow.map(original => {
                const button = document.createElement('button');
                button.type = 'button'; button.dataset.menubarProxy = original.dataset.menubarShortcut || original.className;
                button.setAttribute('role', layers.includes(original) ? 'menuitemradio' : 'menuitem');
                if (layers.includes(original)) button.setAttribute('aria-checked', original.getAttribute('aria-pressed') || 'false');
                button.disabled = original.disabled || original.getAttribute('aria-disabled') === 'true';
                const icon = original.querySelector('svg,.rpg-icon')?.cloneNode(true);
                if (icon) button.append(icon);
                const label = document.createElement('span'); label.textContent = original.getAttribute('aria-label') || original.textContent;
                button.append(label); button.setAttribute('aria-label', label.textContent);
                const shortcut = original.getAttribute('aria-keyshortcuts');
                if (shortcut) { const hint = document.createElement('kbd'); hint.textContent = shortcut; button.append(hint); }
                button.addEventListener('click', () => {
                    closeMenu(true);
                    if (available(original) && !original.disabled && original.getAttribute('aria-disabled') !== 'true') original.click();
                    schedule();
                });
                return button;
            }));
            if (focused) menu.querySelector('button:not(:disabled)')?.focus();
        }
        if (more.hidden) closeMenu();
        else if (!menu.hidden) placeMenu();
    }
    function schedule() { if (!frame && !disposed) frame = requestAnimationFrame(layout); }
    more.addEventListener('click', () => {
        const open = menu.hidden; closeAudio();
        menu.hidden = !open; more.setAttribute('aria-expanded', String(open));
        if (open) { placeMenu(); menu.querySelector('button:not(:disabled)')?.focus(); }
    }, { signal });
    more.addEventListener('keydown', event => {
        if (event.key === 'ArrowDown') { event.preventDefault(); if (menu.hidden) more.click(); else menu.querySelector('button:not(:disabled)')?.focus(); }
    }, { signal });
    menu.addEventListener('keydown', event => {
        const buttons = [...menu.querySelectorAll('button:not(:disabled)')], index = buttons.indexOf(document.activeElement);
        if (['ArrowDown','ArrowUp','Home','End'].includes(event.key)) {
            event.preventDefault();
            const next = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 : (index + (event.key === 'ArrowDown' ? 1 : -1) + buttons.length) % buttons.length;
            buttons[next]?.focus();
        }
    }, { signal });
    audio.addEventListener('click', () => {
        const open = popover.hidden; closeMenu(); popover.hidden = !open; audio.setAttribute('aria-expanded', String(open));
        if (open) popover.querySelector('button')?.focus();
    }, { signal });
    document.addEventListener('keydown', event => {
        if (event.key !== 'Escape') return;
        if (!menu.hidden) { event.preventDefault(); event.stopPropagation(); closeMenu(true); }
        if (!popover.hidden) { event.preventDefault(); event.stopPropagation(); closeAudio(true); }
    }, { signal });
    document.addEventListener('pointerdown', event => {
        if (!menu.contains(event.target) && !more.contains(event.target)) closeMenu();
        if (!popover.contains(event.target) && !audio.contains(event.target)) closeAudio();
    }, { signal });
    document.addEventListener('focusin', event => {
        if (!menu.contains(event.target) && event.target !== more) closeMenu();
        if (!popover.contains(event.target) && event.target !== audio) closeAudio();
    }, { signal });
    const observer = new MutationObserver(records => {
        if (records.some(record => sources.some(button => button === record.target || button.contains(record.target))
            || (record.target.nodeType === 1 ? record.target : record.target.parentElement)?.closest('.game-menubar__brand,.game-menubar__roster')
            || record.type === 'childList' && record.target.matches('.game-menubar__layers'))) schedule();
    });
    observer.observe(bar, { subtree:true, childList:true, characterData:true, attributes:true,
        attributeFilter:['aria-pressed','aria-label','aria-keyshortcuts','aria-disabled','hidden','disabled','title'] });
    function syncAudio() {
        const native = popover.querySelector('.individual-audio__toggle');
        const icon = native?.querySelector('svg');
        if (icon && audio.firstElementChild?.outerHTML !== icon.outerHTML) audio.replaceChildren(icon.cloneNode(true));
    }
    const audioObserver = new MutationObserver(syncAudio);
    audioObserver.observe(popover, { childList:true, subtree:true, attributes:true, attributeFilter:['aria-pressed'] });
    const resize = new ResizeObserver(schedule); resize.observe(bar);
    document.fonts?.ready.then(schedule);
    syncAudio(); layout();
    return () => { disposed = true; abort.abort(); stopAudioEscape(); observer.disconnect(); houseObserver.disconnect(); audioObserver.disconnect(); resize.disconnect(); cancelAnimationFrame(frame); };
}
