import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { mergePatch } from '/static/gravewright_web/vendor/datastar-1.0.3.js';
import { restoreWindow } from './window-controls.js';

// Presentation only: native controls, components and their permission checks own all actions.
export function mountInterfaceMode(table) {
    if (!table.querySelector('.game-dock') || table.dataset.detachedChat === 'true') return {dispose() {}};
    const scope = new AbortController(), { signal } = scope, translator = createTranslator(), t = translator.t;
    const key = `gravewright.interface.v1.${encodeURIComponent(table.dataset.profileId)}.${encodeURIComponent(table.dataset.tableId)}`;
    const choice = table.querySelector('[data-interface-mode-choice]');
    const error = table.querySelector('[data-interface-mode-error]');
    const dock = table.querySelector('.game-dock');
    const nativeSelectors = { chat:'#chat-panel', actors:'#actors-panel', scenes:'#maps-panel', journals:'#journals-panel',
        items:'#items-panel', combat:'#combat-panel', content:'#compendiums-panel' };
    const chatClear = table.querySelector('[data-chat-clear]');
    const chatActions = table.querySelector('[data-chat-compose-actions]');
    const clearOrigin = document.createComment('Chat clear button position');
    chatClear?.before(clearOrigin);
    const panels = new Map(), openState = new WeakMap(), tabs = new Map();
    let mode = 'gravewright', width = 320, collapsed = false, toolsCollapsed = false, active = 'chat', queued = false, initialized = false;
    const toolsToggle = table.querySelector('[data-classic-tools-toggle]');
    dock.querySelector('.game-dock__row').append(toolsToggle);
    const chrome = table.querySelector('[data-classic-sidebar]'), strip = chrome.querySelector('[data-classic-tabs]');
    const bar = chrome.querySelector('.classic-sidebar__bar');
    const restore = table.querySelector('[data-classic-restore]'), minimize = chrome.querySelector('[data-classic-minimize]');
    const resize = chrome.querySelector('[data-classic-resize]'), more = chrome.querySelector('[data-classic-more]');
    const menu = document.createElement('div'); menu.className = 'classic-panel-menu'; menu.hidden = true; menu.setAttribute('role','menu'); table.append(menu);
    const nativeOpen = panel => panel.isConnected && panel.ownerDocument === document && !panel.hidden && panel.style.display !== 'none'
        && !panel.closest('[hidden]') && !panel.classList.contains('gw-frame--detached');
    const buttonFor = id => dock.querySelector(`[data-dock-entry="panel:${id}"]`);
    const allowed = button => button && !button.hidden && !button.disabled && button.getAttribute('aria-disabled') !== 'true';
    function activate(id) {
        active = id; collapsed = false;
        const panel = panels.get(id);
        if (panel) { restoreWindow(panel); if (id === 'chat') mergePatch({_chatMinimized:false}); }
        sync();
    }
    function open(id) {
        const button = buttonFor(id); if (!allowed(button)) return;
        if (!Object.hasOwn(nativeSelectors,id)) { button.click(); return; }
        if (id === 'chat' && !window.gravewrightRealtime?.toggleChat) return;
        if (!panels.has(id) || !nativeOpen(panels.get(id))) button.click();
        activate(id);
    }
    function sync() {
        queued = false;
        if (signal.aborted) return;
        for (const [id, selector] of Object.entries(nativeSelectors)) {
            const panel = document.querySelector(selector);
            if (!panel) { panels.delete(id); continue; }
            panels.set(id, panel);
            if (panel.dataset.classicPanel !== id) panel.dataset.classicPanel = id;
            const opened = nativeOpen(panel), wasOpen = openState.get(panel);
            openState.set(panel, opened);
            if (mode === 'classic' && opened && wasOpen !== true) { active = id; collapsed = false; }
        }
        if (mode !== 'classic') return;
        chrome.hidden = collapsed; restore.hidden = !collapsed;
        const entries = [...dock.querySelectorAll('[data-dock-entry^="panel:"]')];
        const ids = entries.map(button => button.dataset.dockEntry.slice(6));
        for (const [id, tab] of tabs) if (!ids.includes(id)) { tab.remove(); tabs.delete(id); }
        // Native preference handling already orders and moves the original buttons.
        const barStyle = getComputedStyle(bar);
        const slotWidth = parseFloat(barStyle.getPropertyValue('--classic-tab-size'));
        const availableWidth = bar.clientWidth - parseFloat(barStyle.paddingLeft) - parseFloat(barStyle.paddingRight);
        const capacity = Math.max(0, Math.floor(availableWidth / slotWidth) - 2);
        let visibleCount = 0;
        for (const id of ids) {
            const source = buttonFor(id);
            let tab = tabs.get(id);
            if (!tab) {
                tab = document.createElement('button'); tab.type = 'button'; tab.dataset.classicTab = id;
                if (Object.hasOwn(nativeSelectors,id)) tab.setAttribute('role','tab');
                tab.addEventListener('click', () => open(id), {signal});
                tab.append(source.querySelector('svg,.rpg-icon')?.cloneNode(true) || document.createElement('span'));
                tabs.set(id,tab);
            }
            const label = source.getAttribute('aria-label') || id;
            if (tab.title !== label) { tab.title = label; tab.setAttribute('aria-label',label); }
            const pinned = allowed(source) && !source.hasAttribute('data-dock-user-hidden') && source.closest('[data-dock-primary]');
            tab.hidden = !pinned || visibleCount >= capacity;
            if (!tab.hidden) visibleCount++;
            const position = ids.indexOf(id);
            if (strip.children[position] !== tab) strip.insertBefore(tab,strip.children[position] || null);
            const selected = active === id;
            if (Object.hasOwn(nativeSelectors,id) && tab.getAttribute('aria-selected') !== String(selected)) tab.setAttribute('aria-selected',String(selected));
            tab.tabIndex = selected ? 0 : -1;
        }
        bar.style.setProperty('--classic-tabs-track',`${visibleCount}fr`);
        for (const [id, panel] of panels) {
            const hosted = panel.ownerDocument === document && !panel.classList.contains('gw-frame--detached');
            if (hosted && !panel.hasAttribute('data-classic-docked')) {
                panel.setAttribute('data-classic-docked','');
            }
            const show = hosted && id === active && !collapsed;
            if (panel.hasAttribute('data-classic-active') !== show) panel.toggleAttribute('data-classic-active',show);
        }
        const selected = tabs.get(active);
        if (!selected || selected.hidden) [...strip.children].find(tab=>!tab.hidden)?.setAttribute('tabindex','0');
        if (strip.contains(document.activeElement) && document.activeElement.hidden) more.focus();
        more.classList.toggle('classic-sidebar__overflow-active',!!selected?.hidden && !!panels.get(active) && nativeOpen(panels.get(active)));
        if (!menu.hidden) renderMenu();
        if(document.body.hasAttribute('data-classic-collapsed')!==collapsed){
            document.body.toggleAttribute('data-classic-collapsed',collapsed);
            window.dispatchEvent(new Event('gravewright:dock-resize'));
        }
        const current = panels.get(active);
        chrome.querySelector('[data-classic-empty]').hidden = !!current && nativeOpen(current);
    }
    function schedule() { if (!queued) { queued = true; queueMicrotask(sync); } }
    function setWidth(value) {
        width = Math.max(280,Math.min(520,Math.round(Number(value) || 320)));
        document.body.style.setProperty('--classic-sidebar-width',`${width}px`);
        resize.setAttribute('aria-valuenow',String(width));
    }
    function apply(value) {
        closeMenu();
        mode = value?.mode === 'classic' ? 'classic' : 'gravewright'; setWidth(value?.width);
        toolsCollapsed = value?.toolsCollapsed === true;
        updateTools();
        table.dataset.interfaceMode = mode; document.body.dataset.interfaceMode = mode; choice.value = mode;
        if (chatClear && chatActions) {
            if (mode === 'classic' && chatClear.parentElement !== chatActions) chatActions.prepend(chatClear);
            else if (mode !== 'classic' && chatClear.parentNode !== clearOrigin.parentNode) clearOrigin.after(chatClear);
        }
        chrome.hidden = mode !== 'classic' || collapsed; restore.hidden = mode !== 'classic' || !collapsed;
        if (mode !== 'classic') {
            document.body.removeAttribute('data-classic-collapsed');
            for (const panel of panels.values()) { panel.removeAttribute('data-classic-docked'); panel.removeAttribute('data-classic-active'); }
        }
        for (const button of dock.querySelectorAll('[data-dock-tool]')) button.title = button.getAttribute('aria-label') || '';
        sync(); window.dispatchEvent(new Event('gravewright:dock-resize'));
        if (mode === 'classic' && initialized && ![...panels.values()].some(nativeOpen)) open('chat');
    }
    function read() { try { error.hidden = true; apply(JSON.parse(localStorage.getItem(key))); } catch { error.hidden = false; apply(null); } }
    function save(next) {
        next = {toolsCollapsed, ...next};
        try { localStorage.setItem(key,JSON.stringify(next)); error.hidden = true; apply(next); return true; }
        catch { error.hidden = false; choice.value = mode; return false; }
    }
    function beginPreview() {
        const original = {mode, width, toolsCollapsed};
        let persisted = false;
        return {
            setMode(value) { apply({mode: value, width, toolsCollapsed}); },
            save() { const success = save({mode, width, toolsCollapsed}); persisted ||= success; return success; },
            rollback() {
                if (persisted) save(original);
                apply(original);
            },
        };
    }
    choice.addEventListener('change',()=>save({mode:choice.value,width}),{signal});
    function updateTools() {
        toolsToggle.hidden = mode !== 'classic';
        toolsToggle.setAttribute('aria-expanded',String(!toolsCollapsed));
        const label = toolsCollapsed ? t('Expand tools') : t('Collapse tools');
        toolsToggle.title = label;
        toolsToggle.setAttribute('aria-label',label);
        document.body.toggleAttribute('data-classic-tools-collapsed',mode === 'classic' && toolsCollapsed);
    }
    toolsToggle.addEventListener('click',()=>save({mode,width,toolsCollapsed:!toolsCollapsed}),{signal});
    window.addEventListener('storage',event=>{if(event.key===key||event.key===null)read();},{signal});
    minimize.addEventListener('click',()=>{collapsed=true;sync();restore.focus();},{signal});
    restore.addEventListener('click',()=>{collapsed=false;sync();const tab=tabs.get(active);(tab&&!tab.hidden?tab:more).focus();},{signal});
    function closeMenu(focus=false) { menu.hidden=true; more.setAttribute('aria-expanded','false'); if(focus)more.focus(); }
    function renderMenu() {
        const focused = menu.contains(document.activeElement) ? document.activeElement.dataset.classicMenuEntry : null;
        menu.replaceChildren();
        const sources=[...dock.querySelectorAll('[data-dock-entry^="panel:"]')].filter(button=>allowed(button)&&!button.hasAttribute('data-dock-user-hidden')&&tabs.get(button.dataset.dockEntry.slice(6))?.hidden!==false);
        for(const source of sources){
            const item=document.createElement('button');item.type='button';item.setAttribute('role','menuitem');
            item.dataset.classicMenuEntry=source.dataset.dockEntry || source.getAttribute('aria-label') || source.title;
            const glyph=source.querySelector('svg,.rpg-icon');if(glyph)item.append(glyph.cloneNode(true));
            item.append(document.createTextNode(source.getAttribute('aria-label')||source.title||source.textContent));
            item.onclick=()=>{closeMenu(true);const id=source.dataset.dockEntry?.slice(6);if(Object.hasOwn(nativeSelectors,id))open(id);else source.click();};
            menu.append(item);
        }
        if(focused)([...menu.children].find(item=>item.dataset.classicMenuEntry===focused)||menu.firstElementChild||more).focus();
    }
    more.addEventListener('click',()=>{
        if(!menu.hidden){closeMenu();return;}
        renderMenu();
        menu.hidden=false;more.setAttribute('aria-expanded','true');menu.querySelector('button')?.focus();
    },{signal});
    document.addEventListener('pointerdown',event=>{if(!menu.hidden&&!menu.contains(event.target)&&!more.contains(event.target))closeMenu();},{capture:true,signal});
    window.addEventListener('keydown',event=>{
        if(menu.hidden)return;
        if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();closeMenu(true);return;}
        if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){
            const items=[...menu.querySelectorAll('button')],index=items.indexOf(document.activeElement);
            const next=event.key==='Home'?0:event.key==='End'?items.length-1:(index+(event.key==='ArrowDown'?1:-1)+items.length)%items.length;
            event.preventDefault();items[next]?.focus();
        }
    },{capture:true,signal});
    dock.addEventListener('click',event=>{
        if(mode!=='classic')return;
        const id=event.target.closest('[data-dock-entry^="panel:"]')?.dataset.dockEntry.slice(6);
        if(Object.hasOwn(nativeSelectors,id)){active=id;collapsed=false;schedule();}
    },{capture:true,signal});
    strip.addEventListener('keydown',event=>{
        if(!['ArrowLeft','ArrowRight','Home','End'].includes(event.key))return;
        const visible=[...strip.querySelectorAll('button')].filter(tab=>!tab.hidden),index=visible.indexOf(event.target);
        const next=event.key==='Home'?0:event.key==='End'?visible.length-1:(index+(event.key==='ArrowRight'?1:-1)+visible.length)%visible.length;
        if(visible[next]){event.preventDefault();open(visible[next].dataset.classicTab);visible[next].focus();}
    },{signal});
    let dragging=false, previousWidth;
    resize.addEventListener('pointerdown',event=>{if(event.button!==0)return;previousWidth=width;dragging=true;resize.setPointerCapture(event.pointerId);event.preventDefault();},{signal});
    resize.addEventListener('pointermove',event=>{if(dragging)setWidth(innerWidth-event.clientX);},{signal});
    resize.addEventListener('pointerup',()=>{if(dragging){dragging=false;const next=width;setWidth(previousWidth);save({mode,width:next});}},{signal});
    resize.addEventListener('pointercancel',()=>{if(dragging){dragging=false;setWidth(previousWidth);}},{signal});
    resize.addEventListener('keydown',event=>{if(['ArrowLeft','ArrowRight','Home'].includes(event.key)){event.preventDefault();save({mode,width:event.key==='Home'?320:width+(event.key==='ArrowLeft'?16:-16)});}},{signal});
    const observer=new MutationObserver(records=>{
        const surfaces=Object.values(nativeSelectors).join(',');
        const relevant=records.some(record=>{
            if(record.target.closest?.('[data-classic-sidebar],[data-classic-restore],.classic-panel-menu'))return false;
            if(record.type==='attributes')return record.target.matches?.('[data-dock-entry],[data-classic-panel]');
            if(dock.contains(record.target))return true;
            return [...record.addedNodes,...record.removedNodes].some(node=>node.nodeType===1 &&
                (node.matches(surfaces)||node.matches('.ownership-modal-overlay,.game-panel-stack')&&node.querySelector(surfaces)));
        });
        if(relevant)schedule();
    });
    observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden','disabled','aria-disabled','style','aria-label','data-dock-user-hidden']});
    const barResize = new ResizeObserver(schedule);
    barResize.observe(bar);
    read();
    function ready(){
        if(initialized||!window.gravewrightRealtime?.toggleChat)return;
        initialized=true;
        if(mode==='classic'&&![...panels.values()].some(nativeOpen))open('chat');
    }
    window.addEventListener('load',ready,{once:true,signal});
    window.addEventListener('gravewright:connected',ready,{signal});
    if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready,{once:true,signal});else queueMicrotask(ready);
    const offLocale=translator.onChange(()=>{updateTools();schedule();});
    return {beginPreview, dispose() {scope.abort();observer.disconnect();barResize.disconnect();offLocale();menu.remove();}};
}
