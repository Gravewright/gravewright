import { ModuleError } from './lifetime.js';
import { make } from './elements.js';
import { mountModal, suspendActiveModal } from '/static/gravewright_table/modal.js';
import { confirmRemoval } from '/static/gravewright_table/form-modal.js';
import { registerEscapeClose } from '/static/gravewright_web/escape.js';
import { styler } from './styles.js';
import { createForm } from './module-form.js';

const invalid = message => { throw new ModuleError('invalid_data', message); };
const COVERS = { map: '.game-table__scene-frame', table: '#table-workspace' };
const BACKDROPS = new Set(['none', 'dim', 'blur']);
// What modules open over the map: sheets, their windows and modals. The panels of the table stay.
const ASIDE = '.actor-directory__sheet, .token-sheet, .item-sheet, .gw-module-window, .ownership-modal-overlay';
let count = 0, stage, aside = 0, bringBack = [];

/** Takes the open windows off the map; the last one to finish brings them back. */
function stepAside() {
  if (!aside++) {
    const resume = suspendActiveModal(), moved = [...document.querySelectorAll(ASIDE)];
    for (const element of moved) element.setAttribute('data-gw-aside', '');
    bringBack = [() => moved.forEach(element => element.removeAttribute('data-gw-aside')), resume];
  }
  let over = false;
  return () => {
    if (over) return;
    over = true;
    if (!--aside) for (const work of bringBack.splice(0)) work();
  };
}

/** api.screen for one module: windows, modals, the stage, forms and the removal question. */
export function createScreen({ module, role, t, sources, report }) {
  const { life } = module;
  const known = (where, options, names) => {
    life.check();
    if (!options || typeof options !== 'object') invalid(`${where} takes an object.`);
    for (const name of Object.keys(options)) if (!names.includes(name)) invalid(`${where} has no option "${name}".`);
    if (typeof options.render !== 'function') invalid(`${where} needs a render function.`);
  };
  /** Draws with the module's function and answers how to undo it. */
  const draw = (render, ...values) => {
    let cleanup, ended = false;
    const keep = result => { if (typeof result !== 'function') return; if (ended) safely(result); else cleanup = result; };
    const safely = work => { try { work(); } catch (error) { report(error, module); } };
    const result = render(...values);
    if (typeof result?.then === 'function') result.then(keep, error => report(error, module)); else keep(result);
    return () => { ended = true; if (cleanup) safely(cleanup); cleanup = undefined; };
  };

  function frame(where, options, modal) {
    known(where, options, ['title', 'width', 'render', 'canClose', 'onClose']);
    const { width = 420, render, canClose, onClose } = options;
    const look = module.styles.look();
    let { title } = options, element, undo, unlink = () => {}, stopEscape, previous, undress, asking;
    if (typeof title !== 'string' || !title.trim()) invalid(`${where} needs a title.`);
    if (!Number.isFinite(width) || width < 200 || width > 1600) invalid(`${where}: "width" goes from 200 to 1600.`);
    if (canClose !== undefined && typeof canClose !== 'function') invalid(`${where}: "canClose" is a function.`);
    const key = `module-${module.id}-${++count}`;
    /** true, false, or the promise of either: one question at a time. */
    const mayClose = force => {
      if (force === true || !canClose) return true;
      if (asking) return asking;
      let answer;
      // A question that fails at once never traps the person in the window.
      try { answer = canClose(); } catch (error) { report(error, module); return true; }
      if (typeof answer?.then !== 'function') return answer !== false;
      const exit = element.querySelector('header [data-close]');
      exit?.setAttribute('aria-busy', 'true');
      return asking = Promise.resolve(answer).then(value => value !== false, error => {
        // What was not saved is still in the window.
        if (!life.signal.aborted) void module.act(() => { throw error; });
        return false;
      }).finally(() => { asking = undefined; exit?.removeAttribute('aria-busy'); });
    };
    /** Closes now when it can. The answer says whether this window is gone. */
    const leave = (force, finish) => {
      const current = element, may = current ? mayClose(force) : true;
      const end = yes => { if (yes && current && element === current) finish(); return element !== current || !current; };
      return typeof may === 'boolean' ? Promise.resolve(end(may)) : may.then(end);
    };
    const closed = () => {
      if (!element) return;
      const gone = element;
      element = undefined;
      undress?.();
      unlink(); stopEscape?.(); undo?.(); undo = undefined;
      if (!modal) { gone.dispatchEvent(new Event('close')); gone.remove(); if (previous?.isConnected) previous.focus({ preventScroll: true }); }
      try { onClose?.(); } catch (error) { report(error, module); }
    };
    const handle = Object.freeze({
      get isOpen() { return !!element; },
      style: styler(look, () => handle),
      open() {
        life.check();
        if (element) { element.focus({ preventScroll: true }); return handle; }
        previous = document.activeElement;
        const id = `gw-module-title-${crypto.randomUUID()}`, body = make(document, 'div', { class: 'gw-module-window__body' });
        const exit = make(document, 'button', { type: 'button', 'data-close': true, 'aria-label': t('Close') }, '×');
        element = make(document, 'section', { class: `gw-module-window${modal ? ' table-modal-window' : ''}`, role: 'dialog', 'data-movable': true, 'data-window-key': key,
          'data-window-sizing': 'content', 'data-window-top-boundary': modal ? null : '.game-menubar', 'data-module': module.id, 'aria-labelledby': id, tabindex: '-1' },
        make(document, 'header', { 'data-move-handle': true }, make(document, 'strong', { id }, title), exit), body);
        element.style.width = `min(${width}px, calc(100vw - 16px))`;
        undress = look.dress(element);
        exit.onclick = () => handle.close();
        try { undo = draw(render, body, handle); }
        catch (error) { element = undefined; throw error; }
        unlink = life.link(() => handle.close(true));
        if (modal) {
          element.addEventListener('close', closed, { once: true });
          mountModal(element, { nested: true });
          // The table closes a modal through the element too.
          const close = element.close;
          element.close = force => leave(force, () => close(force));
        }
        else {
          stopEscape = registerEscapeClose(element, () => handle.close());
          document.body.append(element);
        }
        // Work starts in the content, not in the controls of the title bar.
        (body.querySelector('input,select,textarea,button,a[href],[tabindex="0"]') ?? element).focus({ preventScroll: true });
        return handle;
      },
      close: force => modal && element ? element.close(force === true) : leave(force, closed),
      update(changes = {}) {
        if (changes.title !== undefined) {
          if (typeof changes.title !== 'string' || !changes.title.trim()) invalid(`${where} needs a title.`);
          title = changes.title;
          const heading = element?.querySelector('header strong');
          if (heading) heading.textContent = title;
        }
      },
    });
    return handle;
  }

  function openStage(options) {
    known('api.screen.stage', options, ['source', 'backdrop', 'cover', 'enter', 'exit', 'render']);
    const { source, backdrop = 'dim', cover = 'map', enter = 0, exit = 0, render } = options;
    if (!BACKDROPS.has(backdrop)) invalid('api.screen.stage: "backdrop" is none, dim or blur.');
    if (!Object.hasOwn(COVERS, cover)) invalid('api.screen.stage: "cover" is map or table.');
    if (![enter, exit].every(time => Number.isFinite(time) && time >= 0 && time <= 10_000)) invalid('api.screen.stage: "enter" and "exit" go up to 10000 ms.');
    if (source !== undefined && !sources.has(source)) invalid('api.screen.stage: "source" is an api.live.value.');
    const look = module.styles.look();
    let root, undo, showing = null, stopEscape, undress;
    const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
    const fade = (element, from, to, duration) => duration && !calm()
      ? element.animate([{ opacity: from }, { opacity: to }], { duration, easing: 'ease-out', fill: 'forwards' }).finished.catch(() => {}) : Promise.resolve();
    const hide = () => {
      if (!root) return;
      const old = root, clean = undo;
      root = undo = undefined; undress?.(); stopEscape?.(); stopEscape = undefined;
      if (stage === self) stage = undefined;
      old.setAttribute('data-leaving', '');
      void fade(old, 1, 0, life.signal.aborted ? 0 : exit).then(() => { clean?.(); old.remove(); });
    };
    // The GM ends it for everybody; a stage only this person opened is theirs to close.
    const dismiss = () => {
      hide();
      if (source && role === 'gm') void module.act(() => source.clear());
    };
    const show = value => {
      const place = document.querySelector(COVERS[cover]);
      if (!place) return;
      const fresh = !root;
      if (fresh) {
        if (stage && stage !== self) stage.hide();
        stage = self;
        root = make(document, 'div', { class: 'gw-stage', 'data-backdrop': backdrop, 'data-cover': cover, 'data-module': module.id });
        undress = look.dress(root);
        place.append(root);
      } else { undo?.(); undo = undefined; root.replaceChildren(); }
      const content = make(document, 'div', { class: 'gw-stage__content' });
      root.append(content);
      if (role === 'gm' || !source) {
        const button = make(document, 'button', { type: 'button', class: 'gw-stage__close', 'aria-label': t('Close'), title: t('Close') }, '×');
        button.addEventListener('click', dismiss);
        root.append(button);
        if (fresh) stopEscape = registerEscapeClose(root, dismiss);
      }
      try { undo = draw(render, content, value); }
      catch (error) { report(error, module); }
      if (fresh) void fade(root, 0, 1, enter);
    };
    const self = { hide };
    let unlink = () => {};
    const stop = source?.onChange(value => {
      if (value === null) { showing = null; hide(); return; }
      showing = value; show(value);
    });
    const remove = () => { unlink(); stop?.(); hide(); look.close(); };
    unlink = life.link(remove);
    const handle = Object.freeze({
      get isOpen() { return !!root; },
      style: styler(look, () => handle),
      open(value = showing) { life.check(); show(value); },
      close: hide, remove,
    });
    return handle;
  }

  return Object.freeze({
    window: options => frame('api.screen.window', options, false),
    modal: options => frame('api.screen.modal', options, true).open(),
    stage: openStage,
    /** Runs `run` with the windows over the map out of the way. */
    async aside(run) {
      life.check();
      if (typeof run !== 'function') invalid('api.screen.aside takes a function.');
      const back = stepAside(), unlink = life.link(back);
      try { return await run(); } finally { unlink(); back(); }
    },
    form: options => { life.check(); return createForm({ module, t, options }); },
    confirm({ title, text, name, label } = {}) {
      life.check();
      if (typeof title !== 'string' || !title.trim()) invalid('api.screen.confirm needs a title.');
      return new Promise(resolve => {
        let accepted = false;
        const modal = confirmRemoval({ title, text, name, ...(label ? { submitLabel: label } : {}), action() { accepted = true; } });
        if (!modal) { resolve(false); return; }
        const unlink = life.link(() => modal.close(true));
        modal.addEventListener('close', () => { unlink(); resolve(accepted); }, { once: true });
      });
    },
  });
}
